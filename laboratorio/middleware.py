"""
Middleware para manejo centralizado de errores sin exposición de internals
"""
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError
from django.core.exceptions import ValidationError
import logging
import json

logger = logging.getLogger(__name__)


class SafeErrorHandlingMiddleware:
    """
    Middleware que intercepta todas las excepciones y devuelve
    respuestas seguras sin exponer detalles internos.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            response = self.get_response(request)
            return response
        except IntegrityError as e:
            logger.warning(f"IntegrityError en {request.path}: {e}")
            return self._create_error_response(
                'Datos duplicados o restricción violada',
                status.HTTP_409_CONFLICT
            )
        except ValidationError as e:
            logger.warning(f"ValidationError en {request.path}: {e}")
            return self._create_error_response(
                'Los datos proporcionados no son válidos',
                status.HTTP_400_BAD_REQUEST
            )
        except PermissionError as e:
            logger.warning(f"PermissionError en {request.path}: {e}")
            return self._create_error_response(
                'No tienes permisos para realizar esta acción',
                status.HTTP_403_FORBIDDEN
            )
        except ValueError as e:
            logger.warning(f"ValueError en {request.path}: {e}")
            return self._create_error_response(
                'Valor inválido en la solicitud',
                status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            # Log error completo para debugging
            logger.exception(f"Unhandled exception en {request.path}")
            return self._create_error_response(
                'Error procesando tu solicitud. Inténtalo de nuevo más tarde.',
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _create_error_response(self, message, http_status):
        """Crea una respuesta de error segura"""
        return Response(
            {'error': message},
            status=http_status
        )


class RequestLoggingMiddleware:
    """
    Middleware que registra acceso a endpoints sin información sensible
    """

    def __init__(self, get_response):
        self.get_response = get_response
        # Rutas sensibles a no loguear
        self.sensitive_paths = [
            '/api/token/',
            '/api/login/',
            '/api/register/',
            '/api/auth/',
        ]

    def __call__(self, request):
        # Log acceso a endpoint
        if not any(path in request.path for path in self.sensitive_paths):
            user = request.user if request.user.is_authenticated else 'anonymous'
            logger.info(f"API Access: {request.method} {request.path} - User: {user}")

        response = self.get_response(request)

        # Log respuesta
        if response.status_code >= 400 and not any(path in request.path for path in self.sensitive_paths):
            logger.warning(f"API Error: {request.method} {request.path} - Status: {response.status_code}")

        return response
