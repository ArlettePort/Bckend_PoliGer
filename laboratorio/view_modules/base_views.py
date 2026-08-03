"""
Vistas base y mixins para el laboratorio
"""
from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework.exceptions import ValidationError as DRFValidationError
from django.core.exceptions import ValidationError
from django.db import IntegrityError
import logging

logger = logging.getLogger(__name__)


class OptimizedPagination(PageNumberPagination):
    """Paginación optimizada"""
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class BaseServiceViewSet(viewsets.ModelViewSet):
    """
    ViewSet base que utiliza servicios de negocio
    """
    service_class = None
    pagination_class = OptimizedPagination
    permission_classes = [IsAuthenticated]
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.service_class:
            self.service = self.service_class()
    
    def get_queryset(self):
        """Obtiene queryset usando el servicio"""
        if hasattr(self.service, 'get_all'):
            return self.service.get_all(user=self.request.user)
        return super().get_queryset()
    
    def list(self, request, *args, **kwargs):
        """Lista registros usando paginación DRF nativa"""
        try:
            return super().list(request, *args, **kwargs)
        except Exception as e:
            logger.error(f"Error en list: {e}")
            return Response(
                {'error': 'Error obteniendo datos'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def retrieve(self, request, *args, **kwargs):
        """Obtiene un registro específico usando el servicio"""
        try:
            obj_id = kwargs.get('pk')
            obj = self.service.get_by_id(obj_id, user=request.user)
            
            if not obj:
                return Response(
                    {'error': 'Registro no encontrado'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            serializer = self.get_serializer(obj)
            return Response(serializer.data)
        
        except Exception as e:
            logger.error(f"Error en retrieve: {e}")
            return Response(
                {'error': 'Error obteniendo registro'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def create(self, request, *args, **kwargs):
        """Crea un registro usando el servicio"""
        try:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            obj = self.service.create(serializer.validated_data, user=request.user)

            # Invalidar caches relacionados si el servicio lo soporta
            if hasattr(self.service, 'invalidate_related_caches'):
                self.service.invalidate_related_caches()

            response_serializer = self.get_serializer(obj)
            return Response(response_serializer.data, status=status.HTTP_201_CREATED)

        except DRFValidationError as e:
            return Response(
                {'error': e.detail},
                status=status.HTTP_400_BAD_REQUEST
            )
        except ValidationError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        except IntegrityError as e:
            logger.warning(f"IntegrityError en create: {e}")
            return Response(
                {'error': 'Registro duplicado o restricción de integridad violada'},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            logger.error(f"Error en create: {e}")
            return Response(
                {'error': 'Error creando registro'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def update(self, request, *args, **kwargs):
        """Actualiza un registro usando el servicio"""
        try:
            obj_id = kwargs.get('pk')
            partial = kwargs.pop('partial', False)

            serializer = self.get_serializer(data=request.data, partial=partial)
            serializer.is_valid(raise_exception=True)

            obj = self.service.update(obj_id, serializer.validated_data, user=request.user)

            if not obj:
                return Response(
                    {'error': 'Registro no encontrado'},
                    status=status.HTTP_404_NOT_FOUND
                )

            # Invalidar caches relacionados si el servicio lo soporta
            if hasattr(self.service, 'invalidate_related_caches'):
                self.service.invalidate_related_caches()

            response_serializer = self.get_serializer(obj)
            return Response(response_serializer.data)

        except DRFValidationError as e:
            return Response(
                {'error': e.detail},
                status=status.HTTP_400_BAD_REQUEST
            )
        except ValidationError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        except IntegrityError as e:
            logger.warning(f"IntegrityError en update: {e}")
            return Response(
                {'error': 'Registro duplicado o restricción de integridad violada'},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            logger.error(f"Error en update: {e}")
            return Response(
                {'error': 'Error actualizando registro'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def destroy(self, request, *args, **kwargs):
        """Elimina un registro usando el servicio"""
        try:
            obj_id = kwargs.get('pk')
            success = self.service.delete(obj_id, user=request.user)
            
            if not success:
                return Response(
                    {'error': 'Registro no encontrado'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            # Invalidar caches relacionados si el servicio lo soporta
            if hasattr(self.service, 'invalidate_related_caches'):
                self.service.invalidate_related_caches()
            
            return Response(status=status.HTTP_204_NO_CONTENT)
        
        except IntegrityError as e:
            logger.warning(f"IntegrityError en destroy: {e}")
            return Response(
                {'error': 'No se puede eliminar el registro porque tiene datos asociados'},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            logger.error(f"Error en destroy: {e}")
            return Response(
                {'error': 'Error eliminando registro'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ErrorHandlerMixin:
    """
    Mixin para manejo consistente de errores sin exposición de internals
    - Registra detalles completos en logs
    - Devuelve al cliente solo mensajes genéricos seguros
    """

    # Mapeo de errores internos a mensajes públicos seguros
    ERROR_MESSAGES = {
        'database_constraint': 'Datos duplicados o restricción violada. Verifica que los datos sean únicos.',
        'not_found': 'Recurso no encontrado.',
        'permission_denied': 'No tienes permisos para realizar esta acción.',
        'validation_failed': 'Los datos proporcionados no son válidos.',
        'server_error': 'Error procesando tu solicitud. Inténtalo de nuevo más tarde.',
        'timeout': 'La solicitud tardó demasiado. Inténtalo de nuevo.',
        'malformed_request': 'Solicitud inválida. Verifica el formato de los datos.',
    }

    def _sanitize_error_message(self, error_str: str) -> str:
        """Sanitiza mensajes de error para no exponer internals"""
        # Palabras/patrones peligrosos a filtrar
        dangerous_patterns = [
            'database',
            'postgresql',
            'mysql',
            'sql',
            'table',
            'column',
            'constraint',
            'traceback',
            'line',
            'file',
            'import',
            'module',
            'settings.py',
            'settings.SECRET_KEY',
            'environ',
            'DEBUG',
            'ALLOWED_HOSTS',
        ]

        result = error_str.lower()
        for pattern in dangerous_patterns:
            if pattern in result:
                return self.ERROR_MESSAGES['server_error']

        return error_str

    def handle_error(self, error, default_message="Error en la operación", http_status=None):
        """Maneja errores de forma consistente sin exponer internals"""

        # Validación - retornar campos específicos
        if isinstance(error, (ValidationError, DRFValidationError)):
            logger.warning(f"{default_message} - Validation Error: {error}")

            if hasattr(error, 'message_dict'):
                # Mantener estructura de validación pero sanitizar mensajes
                sanitized = {}
                for field, msgs in error.message_dict.items():
                    sanitized[field] = [self._sanitize_error_message(str(m)) for m in msgs]
                return Response(
                    {'error': 'Validación fallida', 'details': sanitized},
                    status=status.HTTP_400_BAD_REQUEST
                )
            elif hasattr(error, 'detail'):
                msg = self._sanitize_error_message(str(error.detail))
                return Response(
                    {'error': msg},
                    status=status.HTTP_400_BAD_REQUEST
                )
            else:
                msg = self._sanitize_error_message(str(error))
                return Response(
                    {'error': msg},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # Integrity - no exponer estructura de base de datos
        if isinstance(error, IntegrityError):
            logger.warning(f"{default_message} - IntegrityError: {error}")
            return Response(
                {'error': self.ERROR_MESSAGES['database_constraint']},
                status=status.HTTP_409_CONFLICT
            )

        # Generic server error - nunca exponer el mensaje interno
        logger.error(f"{default_message}: {type(error).__name__}: {str(error)}")

        # Usar http_status si se proporciona, sino 500
        final_status = http_status or status.HTTP_500_INTERNAL_SERVER_ERROR

        return Response(
            {'error': self.ERROR_MESSAGES['server_error']},
            status=final_status
        )

    def handle_not_found(self):
        """Maneja 404 de forma segura"""
        return Response(
            {'error': self.ERROR_MESSAGES['not_found']},
            status=status.HTTP_404_NOT_FOUND
        )

    def handle_permission_denied(self):
        """Maneja 403 de forma segura"""
        logger.warning("Acceso denegado a recurso protegido")
        return Response(
            {'error': self.ERROR_MESSAGES['permission_denied']},
            status=status.HTTP_403_FORBIDDEN
        )


class CacheInvalidationMixin:
    """
    Mixin para invalidación de cache
    """
    
    def invalidate_caches(self, cache_keys):
        """Invalida múltiples caches"""
        from django.core.cache import cache
        
        for key in cache_keys:
            cache.delete(key)
            logger.info(f"Cache invalidado: {key}")


class SearchMixin:
    """
    Mixin para funcionalidad de búsqueda SEGURA
    - Valida search term
    - Valida search fields
    - Previene injection attacks
    """
    from ..validators import InputValidator

    def apply_search(self, queryset, search_term, search_fields):
        """Aplica búsqueda segura en múltiples campos"""
        if not search_term or not search_fields:
            return queryset

        from django.db.models import Q
        from ..validators import InputValidator
        from django.core.exceptions import ValidationError as DjangoValidationError

        # Validar search term
        try:
            search_term = InputValidator.validate_search_query(search_term)
        except DjangoValidationError:
            logger.warning(f"Invalid search term rejected: {search_term[:50]}")
            return queryset  # Retornar queryset sin filtro si falla validación

        if not search_term:
            return queryset

        search_query = Q()
        for field in search_fields:
            search_query |= Q(**{f"{field}__icontains": search_term})

        return queryset.filter(search_query)