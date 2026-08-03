"""
Manejo centralizado de operaciones asincrónicas con polling mechanism
"""
from rest_framework.response import Response
from rest_framework import status
from django.core.cache import cache
from celery.result import AsyncResult
import logging
import uuid

logger = logging.getLogger(__name__)


class AsyncOperation:
    """Clase que encapsula una operación asincrónica con estado"""

    def __init__(self, operation_id=None):
        self.operation_id = operation_id or str(uuid.uuid4())
        self.cache_key = f"async_op:{self.operation_id}"
        self.cache_timeout = 3600  # 1 hora

    def start(self, task_func, *args, **kwargs):
        """Inicia una operación asincrónica"""
        try:
            # Guardar estado inicial
            self._set_state('PENDING', progress=0, message='Operación en cola')

            # Ejecutar task
            celery_result = task_func.delay(*args, **kwargs)

            # Guardar ID de Celery
            self._set_state('PENDING', progress=0, message='Operación en cola', celery_task_id=celery_result.id)

            logger.info(f"Operación async iniciada: {self.operation_id} (Celery: {celery_result.id})")
            return self.operation_id

        except Exception as e:
            logger.exception(f"Error iniciando operación async: {e}")
            self._set_state('FAILURE', error=str(e))
            raise

    def _set_state(self, status, progress=0, message='', celery_task_id=None, result=None, error=None):
        """Almacena estado en cache"""
        state = {
            'operation_id': self.operation_id,
            'status': status,
            'progress': progress,
            'message': message,
        }

        if celery_task_id:
            state['celery_task_id'] = celery_task_id
        if result:
            state['result'] = result
        if error:
            state['error'] = error

        cache.set(self.cache_key, state, self.cache_timeout)

    def get_state(self):
        """Obtiene estado actual"""
        state = cache.get(self.cache_key)
        if not state:
            return {
                'operation_id': self.operation_id,
                'status': 'UNKNOWN',
                'error': 'Operación no encontrada'
            }

        # Si hay celery_task_id, obtener estado de Celery
        if 'celery_task_id' in state and state['celery_task_id']:
            celery_result = AsyncResult(state['celery_task_id'])
            state['celery_status'] = celery_result.status

            # Sincronizar estado con Celery
            if celery_result.status == 'STARTED':
                state['status'] = 'STARTED'
                state['progress'] = 50
                state['message'] = 'Procesando operación...'

            elif celery_result.status == 'SUCCESS':
                state['status'] = 'SUCCESS'
                state['progress'] = 100
                state['result'] = celery_result.result

            elif celery_result.status == 'FAILURE':
                state['status'] = 'FAILURE'
                state['progress'] = 0
                state['error'] = 'Error procesando operación'
                logger.error(f"Celery task failed: {celery_result.info}")

            elif celery_result.status == 'RETRY':
                state['status'] = 'RETRY'
                state['progress'] = 25
                state['message'] = 'Reintentando operación...'

            # Actualizar cache con nuevo estado
            cache.set(self.cache_key, state, self.cache_timeout)

        return state

    def delete(self):
        """Elimina el estado de la operación"""
        cache.delete(self.cache_key)


class AsyncOperationResponse:
    """Helper para crear respuestas consistentes para operaciones async"""

    @staticmethod
    def initiate(operation_id, operation_name='operación'):
        """Respuesta al iniciar una operación"""
        return Response(
            {
                'success': True,
                'message': f'{operation_name} iniciada',
                'operation_id': operation_id,
                'status_url': f'/api/async-operations/{operation_id}/',
            },
            status=status.HTTP_202_ACCEPTED
        )

    @staticmethod
    def status(state):
        """Respuesta al obtener estado de una operación"""
        response_data = {
            'operation_id': state.get('operation_id'),
            'status': state.get('status'),
            'progress': state.get('progress', 0),
            'message': state.get('message', ''),
        }

        # Agregar resultado si existe
        if state.get('result'):
            response_data['result'] = state['result']

        # Agregar error si existe (NO exponer detalles internos)
        if state.get('error'):
            response_data['error'] = 'Error procesando tu solicitud. Contacta a soporte si el problema persiste.'

        return Response(
            response_data,
            status=status.HTTP_200_OK if state.get('status') != 'UNKNOWN' else status.HTTP_404_NOT_FOUND
        )

    @staticmethod
    def not_found():
        """Respuesta cuando operación no existe"""
        return Response(
            {'error': 'Operación no encontrada'},
            status=status.HTTP_404_NOT_FOUND
        )

    @staticmethod
    def timeout():
        """Respuesta cuando timeout"""
        return Response(
            {'error': 'Tiempo de espera agotado. Por favor intenta de nuevo.'},
            status=status.HTTP_408_REQUEST_TIMEOUT
        )


def create_async_endpoint(task_func, permission_class, request, *task_args, **task_kwargs):
    """
    Helper para crear endpoints que ejecutan tareas asincrónicas.
    Retorna 202 Accepted inmediatamente con operation_id para polling.

    Uso:
        operation_id = create_async_endpoint(
            my_celery_task,
            IsAdministrator,
            request,
            'arg1', 'arg2',
            user_id=request.user.id
        )
        return AsyncOperationResponse.initiate(operation_id)
    """
    # Verificar permisos
    if not permission_class().has_permission(request, None):
        return Response(
            {'error': 'No tienes permisos para esta operación'},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        # Crear operación
        async_op = AsyncOperation()

        # Iniciar task
        async_op.start(task_func, *task_args, **task_kwargs)

        return AsyncOperationResponse.initiate(async_op.operation_id)

    except Exception as e:
        logger.exception(f"Error creando operación async: {e}")
        return Response(
            {'error': 'Error iniciando operación. Intenta de nuevo más tarde.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
