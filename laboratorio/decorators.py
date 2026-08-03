"""
Decoradores para manejo consistente de errores y logging
"""
from functools import wraps
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError
from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
import logging

logger = logging.getLogger(__name__)


def safe_endpoint(view_func):
    """
    Decorador que envuelve un endpoint para manejar errores de forma segura.
    - Registra detalles completos internamente
    - Devuelve al cliente solo mensajes genéricos
    """
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        try:
            return view_func(*args, **kwargs)

        except ValidationError as e:
            logger.warning(f"Validation error in {view_func.__name__}: {e}")
            return Response(
                {'error': 'Los datos proporcionados no son válidos'},
                status=status.HTTP_400_BAD_REQUEST
            )

        except DRFValidationError as e:
            logger.warning(f"DRF Validation error in {view_func.__name__}: {e}")
            error_detail = getattr(e, 'detail', str(e))
            return Response(
                {'error': str(error_detail)},
                status=status.HTTP_400_BAD_REQUEST
            )

        except IntegrityError as e:
            logger.warning(f"Integrity error in {view_func.__name__}: {e}")
            return Response(
                {'error': 'Datos duplicados o restricción de integridad violada'},
                status=status.HTTP_409_CONFLICT
            )

        except PermissionError as e:
            logger.warning(f"Permission denied in {view_func.__name__}: {e}")
            return Response(
                {'error': 'No tienes permisos para realizar esta acción'},
                status=status.HTTP_403_FORBIDDEN
            )

        except ValueError as e:
            logger.warning(f"Invalid value in {view_func.__name__}: {e}")
            return Response(
                {'error': 'Valor inválido en la solicitud'},
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            # Registrar el error completo internamente
            logger.error(
                f"Unhandled exception in {view_func.__name__}: "
                f"{type(e).__name__}: {str(e)}",
                exc_info=True
            )
            # Devolver error genérico al cliente
            return Response(
                {'error': 'Error procesando tu solicitud. Inténtalo de nuevo más tarde.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    return wrapper


def log_endpoint_access(view_func):
    """
    Decorador que registra acceso a endpoints sin exponer datos sensibles
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Loguear acceso sin información sensible
        logger.info(
            f"Endpoint accessed: {request.method} {request.path} "
            f"User: {request.user if request.user.is_authenticated else 'anonymous'}"
        )
        return view_func(request, *args, **kwargs)

    return wrapper


def rate_limit_check(max_requests=10, time_window=60):
    """
    Decorador simple para verificar rate limiting (requiere Redis)
    time_window en segundos
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            from django.core.cache import cache
            from django.utils import timezone

            if not request.user.is_authenticated:
                return view_func(request, *args, **kwargs)

            user_id = request.user.id
            cache_key = f"rate_limit:{user_id}:{view_func.__name__}"

            # Obtener contador actual
            current = cache.get(cache_key, 0)

            if current >= max_requests:
                logger.warning(f"Rate limit exceeded for user {user_id} on {view_func.__name__}")
                return Response(
                    {'error': 'Demasiadas solicitudes. Intenta de nuevo más tarde.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )

            # Incrementar y establecer TTL
            cache.set(cache_key, current + 1, time_window)

            return view_func(request, *args, **kwargs)

        return wrapper
    return decorator


def async_operation(celery_task, operation_name="Operación"):
    """
    Decorador que convierte un endpoint en una operación asincrónica.
    El endpoint ahora retorna 202 Accepted con operation_id para polling.

    Uso:
        @async_operation(generar_reporte_task, "Generación de reporte")
        @api_view(['POST'])
        @permission_classes([IsAuthenticated])
        def generar_reporte(request):
            modelo = request.data.get('modelo')
            return celery_task, modelo, request.user.id
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            from ..async_operations import AsyncOperation, AsyncOperationResponse

            try:
                # Ejecutar view para obtener argumentos de task
                task_args = view_func(request, *args, **kwargs)

                # Si view retorna un Response, es un error
                if isinstance(task_args, Response):
                    return task_args

                # task_args debe ser tupla: (task, arg1, arg2, ...)
                if not isinstance(task_args, tuple) or not task_args:
                    logger.error(f"View {view_func.__name__} debe retornar tupla con task_args")
                    return Response(
                        {'error': 'Error configurando operación asincrónica'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )

                task = task_args[0]
                task_args_list = task_args[1:] if len(task_args) > 1 else ()

                # Crear operación
                async_op = AsyncOperation()
                async_op.start(task, *task_args_list)

                logger.info(f"Operación async iniciada: {operation_name} ({async_op.operation_id})")
                return AsyncOperationResponse.initiate(async_op.operation_id, operation_name)

            except Exception as e:
                logger.exception(f"Error en async_operation decorator: {e}")
                return Response(
                    {'error': 'Error iniciando operación asincrónica'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

        return wrapper
    return decorator
