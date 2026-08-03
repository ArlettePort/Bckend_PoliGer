"""
Rate limiting y throttling centralizado sin exponer detalles internos
Previene: DoS, brute force, resource exhaustion
"""
from rest_framework.throttling import BaseThrottle, UserRateThrottle
from rest_framework.response import Response
from rest_framework import status
from django.core.cache import cache
from django.utils import timezone
import logging
from datetime import timedelta

logger = logging.getLogger(__name__)


class SafeRateLimitResponse(BaseThrottle):
    """
    Throttle que retorna respuestas seguras sin exponer internals.
    Proporciona Retry-After header para clientes.
    """

    def throttle_success(self, request, view):
        return True

    def throttle_failure(self, request, view):
        """Retorna respuesta con Retry-After"""
        response = Response(
            {'error': 'Demasiadas solicitudes. Por favor, intenta de nuevo más tarde.'},
            status=status.HTTP_429_TOO_MANY_REQUESTS
        )
        # Agregar Retry-After header (segundos)
        response['Retry-After'] = '60'
        return response


class GlobalUserThrottle(UserRateThrottle):
    """
    Throttle global: máximo de requests por usuario en ventana de tiempo
    - Usuarios autenticados: 100 requests/minuto
    - Anónimos: 20 requests/minuto
    """
    scope = 'global'

    def get_rate(self):
        if self.request.user and self.request.user.is_authenticated:
            return '100/min'  # 100 por minuto para usuarios
        return '20/min'  # 20 por minuto para anónimos


class ExpensiveOperationThrottle(UserRateThrottle):
    """
    Throttle para operaciones caras (reportes, exportaciones, reentrenamiento)
    - Max 2 operaciones por usuario por hora
    """
    scope = 'expensive_operations'
    rate = '2/hour'


class AuthenticationThrottle(UserRateThrottle):
    """
    Throttle anti-brute-force para autenticación
    - Max 5 intentos fallidos por 15 minutos
    - Max 20 login attempts por 15 minutos
    """
    scope = 'auth'
    rate = '20/15m'  # 20 intentos por 15 minutos


class SearchThrottle(UserRateThrottle):
    """
    Throttle para búsquedas (pueden ser caras en DB)
    - Max 30 búsquedas por minuto
    """
    scope = 'search'
    rate = '30/min'


class BulkOperationThrottle(UserRateThrottle):
    """
    Throttle para operaciones bulk (import CSV, actualización masiva)
    - Max 1 operación por minuto
    - Previene resource exhaustion
    """
    scope = 'bulk_operations'
    rate = '1/min'


class RateLimitChecker:
    """
    Verificador de rate limits personalizado con Redis cache.
    Más control que DRF throttles para casos específicos.
    """

    # Límites personalizados
    LIMITS = {
        'global': {'requests': 100, 'window': 60},  # 100 req/min
        'search': {'requests': 30, 'window': 60},   # 30 búsquedas/min
        'export': {'requests': 2, 'window': 3600},  # 2 export/hora
        'reentrain': {'requests': 1, 'window': 3600},  # 1 reentrain/hora
        'auth_failed': {'requests': 5, 'window': 900},  # 5 fallos/15min
    }

    @staticmethod
    def check_limit(user_id, limit_type='global'):
        """
        Verifica si usuario ha excedido el límite.
        Retorna: (allowed: bool, remaining: int, reset_seconds: int)
        """
        if not user_id:
            return (False, 0, 0)

        limit_config = RateLimitChecker.LIMITS.get(limit_type, RateLimitChecker.LIMITS['global'])
        cache_key = f"rate_limit:{user_id}:{limit_type}"

        # Obtener contador actual
        current = cache.get(cache_key, 0)
        remaining = max(0, limit_config['requests'] - current - 1)

        if current >= limit_config['requests']:
            # Obtener tiempo hasta reset
            ttl = cache.ttl(cache_key) or limit_config['window']
            logger.warning(
                f"Rate limit exceeded: user={user_id}, type={limit_type}, "
                f"limit={limit_config['requests']}, window={limit_config['window']}s"
            )
            return (False, 0, ttl)

        # Incrementar contador y establecer TTL si es nuevo
        if current == 0:
            cache.set(cache_key, 1, limit_config['window'])
        else:
            cache.incr(cache_key)

        return (True, remaining, limit_config['window'])

    @staticmethod
    def reset_limit(user_id, limit_type='global'):
        """Resetea el contador de un usuario (para testing)"""
        cache_key = f"rate_limit:{user_id}:{limit_type}"
        cache.delete(cache_key)
        logger.info(f"Rate limit reset: user={user_id}, type={limit_type}")

    @staticmethod
    def get_remaining(user_id, limit_type='global'):
        """Obtiene requests restantes sin incrementar"""
        if not user_id:
            return 0

        limit_config = RateLimitChecker.LIMITS.get(limit_type, RateLimitChecker.LIMITS['global'])
        cache_key = f"rate_limit:{user_id}:{limit_type}"
        current = cache.get(cache_key, 0)

        return max(0, limit_config['requests'] - current)


class BruteForceProtection:
    """
    Protección contra brute force en endpoints de autenticación.
    Rastrea intentos fallidos y bloquea temporalmente.
    """

    LOCKOUT_THRESHOLD = 5  # 5 intentos fallidos
    LOCKOUT_DURATION = 900  # 15 minutos

    @staticmethod
    def record_failed_attempt(identifier, attempt_type='login'):
        """
        Registra un intento fallido.
        identifier puede ser: username, email, IP address
        """
        cache_key = f"brute_force:{attempt_type}:{identifier}"

        # Obtener intentos previos
        attempts = cache.get(cache_key, 0)

        if attempts >= BruteForceProtection.LOCKOUT_THRESHOLD:
            logger.warning(
                f"Brute force lockout: type={attempt_type}, identifier={identifier}, "
                f"attempts={attempts + 1}"
            )
            return {
                'blocked': True,
                'remaining_lockout': cache.ttl(cache_key) or BruteForceProtection.LOCKOUT_DURATION
            }

        # Incrementar intentos
        cache.set(cache_key, attempts + 1, BruteForceProtection.LOCKOUT_DURATION)

        return {
            'blocked': False,
            'attempts_remaining': BruteForceProtection.LOCKOUT_THRESHOLD - attempts - 1
        }

    @staticmethod
    def record_successful_attempt(identifier, attempt_type='login'):
        """Resetea contador al éxito"""
        cache_key = f"brute_force:{attempt_type}:{identifier}"
        cache.delete(cache_key)

    @staticmethod
    def is_blocked(identifier, attempt_type='login'):
        """Verifica si un identifier está bloqueado"""
        cache_key = f"brute_force:{attempt_type}:{identifier}"
        attempts = cache.get(cache_key, 0)
        return attempts >= BruteForceProtection.LOCKOUT_THRESHOLD

    @staticmethod
    def get_lockout_time(identifier, attempt_type='login'):
        """Obtiene tiempo restante de bloqueo"""
        cache_key = f"brute_force:{attempt_type}:{identifier}"
        ttl = cache.ttl(cache_key)
        return max(0, ttl or 0)


def rate_limit_decorator(limit_type='global'):
    """
    Decorador para aplicar rate limiting a funciones específicas.

    Uso:
        @rate_limit_decorator('export')
        def generate_report(request):
            ...
    """
    from functools import wraps

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return view_func(request, *args, **kwargs)

            user_id = request.user.id
            allowed, remaining, reset_seconds = RateLimitChecker.check_limit(user_id, limit_type)

            if not allowed:
                logger.warning(
                    f"Rate limit exceeded for {view_func.__name__}: "
                    f"user={user_id}, type={limit_type}, reset_in={reset_seconds}s"
                )
                response = Response(
                    {
                        'error': 'Demasiadas solicitudes. Por favor, intenta de nuevo más tarde.',
                        'retry_after': reset_seconds
                    },
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )
                response['Retry-After'] = str(reset_seconds)
                return response

            return view_func(request, *args, **kwargs)

        return wrapper
    return decorator


def extract_client_ip(request):
    """
    Extrae la IP del cliente de manera segura.
    Considera proxies y headers X-Forwarded-For.
    """
    # Header X-Forwarded-For puede contener múltiples IPs (client, proxy1, proxy2)
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        # Tomar la primera IP (cliente real)
        ip = x_forwarded_for.split(',')[0].strip()
        return ip

    return request.META.get('REMOTE_ADDR', 'unknown')
