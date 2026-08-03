"""
Vistas para manejo de operaciones asincrónicas con polling
"""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from ..async_operations import AsyncOperation, AsyncOperationResponse
from ..validators import InputValidator
from django.core.exceptions import ValidationError as DjangoValidationError
import logging

logger = logging.getLogger(__name__)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_async_operation_status(request, operation_id):
    """
    Obtiene el estado de una operación asincrónica.
    Endpoint genérico para polling de cualquier operación async.

    Respuesta (200 OK):
    {
        "operation_id": "uuid...",
        "status": "PENDING|STARTED|SUCCESS|FAILURE|UNKNOWN",
        "progress": 0-100,
        "message": "...",
        "result": {...},  # Solo si SUCCESS
        "error": "..."    # NO expone detalles internos
    }
    """
    try:
        # Validar operation_id (debe ser UUID válido)
        try:
            operation_id = InputValidator.validate_string(
                operation_id,
                'operation_id',
                max_length=36,
                allow_empty=False
            )
        except DjangoValidationError:
            return AsyncOperationResponse.not_found()

        # Obtener operación
        async_op = AsyncOperation(operation_id)
        state = async_op.get_state()

        # Retornar estado
        return AsyncOperationResponse.status(state)

    except Exception as e:
        logger.exception(f"Error obteniendo estado de operación: {operation_id}")
        return Response(
            {'error': 'Error obteniendo estado. Intenta de nuevo más tarde.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_async_operation(request, operation_id):
    """
    Elimina una operación completada del caché.
    Útil para limpiar operaciones finalizadas.
    """
    try:
        try:
            operation_id = InputValidator.validate_string(
                operation_id,
                'operation_id',
                max_length=36,
                allow_empty=False
            )
        except DjangoValidationError:
            return Response(
                {'error': 'ID de operación inválido'},
                status=status.HTTP_400_BAD_REQUEST
            )

        async_op = AsyncOperation(operation_id)
        async_op.delete()

        return Response(
            {'message': 'Operación eliminada'},
            status=status.HTTP_204_NO_CONTENT
        )

    except Exception as e:
        logger.exception(f"Error eliminando operación: {operation_id}")
        return Response(
            {'error': 'Error eliminando operación'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
