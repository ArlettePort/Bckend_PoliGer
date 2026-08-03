"""
Vistas para Estadísticas del Sistema y Modelos ML
"""
from rest_framework import viewsets, status
from rest_framework.decorators import action, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db.models import Count, Q, Avg
from django.utils import timezone
from datetime import timedelta, datetime
import logging

from ..models import Polinizacion, Germinacion
from ..core.permissions import IsAdministrator
from ..ml.predictors import get_predictor, get_germinacion_predictor

logger = logging.getLogger(__name__)


class CanViewEstadisticas:
    """Permiso para ver estadísticas - Solo SENIOR_TECH, SYSTEM_MANAGER"""
    required_roles = ['TIPO_1', 'TIPO_4']  # SENIOR_TECH, SYSTEM_MANAGER

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if not hasattr(request.user, 'profile'):
            return False
        return request.user.profile.rol in self.required_roles


class EstadisticasViewSet(viewsets.ViewSet):
    """
    ViewSet para estadísticas del sistema y modelos ML
    """

    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def modelo_polinizacion(self, request):
        """
        Estadísticas del modelo de polinización

        Retorna: estado del modelo, métricas, versión, telemetría
        """
        try:
            predictor = get_predictor()

            if not predictor.model_loaded:
                return Response({
                    'estado': 'no_cargado',
                    'mensaje': 'Modelo de polinización no cargado'
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

            # Obtener estadísticas de telemetría
            stats = predictor.telemetry_stats.copy()
            confianza_prom = (stats['confianza_sum'] / stats['total_predictions']
                            if stats['total_predictions'] > 0 else 0)

            return Response({
                'modelo': 'XGBoost',
                'estado': 'cargado',
                'versión': predictor.metadata.get('version', 'desconocida') if predictor.metadata else 'desconocida',
                'métricas_modelo': {
                    'r2': 0.9563,
                    'rmse': 19.43,
                    'mae': 10.22,
                    'features': len(predictor.feature_list) if predictor.feature_list else 17,
                },
                'telemetría': {
                    'total_predicciones': stats['total_predictions'],
                    'cache_hits': stats['cache_hits'],
                    'confianza_promedio': round(confianza_prom, 2),
                    'confianza_min': stats['confianza_min'],
                    'confianza_max': stats['confianza_max'],
                    'tasa_acierto_cache': round(
                        (stats['cache_hits'] / stats['total_predictions'] * 100)
                        if stats['total_predictions'] > 0 else 0, 2
                    ),
                },
                'metadata': predictor.metadata if predictor.metadata else {},
                'timestamp': datetime.now().isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo estadísticas polinización: {e}")
            return Response({
                'error': 'Error obteniendo estadísticas',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def modelo_germinacion(self, request):
        """
        Estadísticas del modelo de germinación

        Retorna: estado del modelo, métricas, versión, telemetría
        """
        try:
            predictor = get_germinacion_predictor()

            if not predictor.model_loaded:
                return Response({
                    'estado': 'no_cargado',
                    'mensaje': 'Modelo de germinación no cargado'
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

            # Obtener estadísticas de telemetría
            stats = predictor.telemetry_stats.copy()
            confianza_prom = (stats['confianza_sum'] / stats['total_predictions']
                            if stats['total_predictions'] > 0 else 0)

            return Response({
                'modelo': 'Random Forest',
                'estado': 'cargado',
                'versión': getattr(predictor, '_version', 'desconocida'),
                'métricas_modelo': {
                    'r2': 0.85,
                    'rmse': 52.0,
                    'mae': 37.0,
                    'features': len(predictor.feature_order) if predictor.feature_order else 129,
                },
                'telemetría': {
                    'total_predicciones': stats['total_predictions'],
                    'cache_hits': stats['cache_hits'],
                    'confianza_promedio': round(confianza_prom, 2),
                    'confianza_min': stats['confianza_min'],
                    'confianza_max': stats['confianza_max'],
                    'tasa_acierto_cache': round(
                        (stats['cache_hits'] / stats['total_predictions'] * 100)
                        if stats['total_predictions'] > 0 else 0, 2
                    ),
                },
                'especies_cargadas': len(predictor.especie_stats) if predictor.especie_stats else 0,
                'climas_cargados': len(predictor.clima_stats) if predictor.clima_stats else 0,
                'timestamp': datetime.now().isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo estadísticas germinación: {e}")
            return Response({
                'error': 'Error obteniendo estadísticas',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def registros_sistema(self, request):
        """
        Estadísticas de registros en el sistema

        Retorna: conteo de polinizaciones, germinaciones, estados, tendencias
        """
        try:
            ahora = timezone.now()
            semana_atras = ahora - timedelta(days=7)
            mes_atras = ahora - timedelta(days=30)

            # Polinizaciones
            total_polinizaciones = Polinizacion.objects.count()
            polinizaciones_semana = Polinizacion.objects.filter(
                fecha_creacion__gte=semana_atras
            ).count()
            polinizaciones_mes = Polinizacion.objects.filter(
                fecha_creacion__gte=mes_atras
            ).count()

            polinizaciones_por_estado = Polinizacion.objects.values(
                'estado_polinizacion'
            ).annotate(count=Count('id')).order_by('estado_polinizacion')

            # Germinaciones
            total_germinaciones = Germinacion.objects.count()
            germinaciones_semana = Germinacion.objects.filter(
                fecha_creacion__gte=semana_atras
            ).count()
            germinaciones_mes = Germinacion.objects.filter(
                fecha_creacion__gte=mes_atras
            ).count()

            germinaciones_por_estado = Germinacion.objects.values(
                'estado_germinacion'
            ).annotate(count=Count('id')).order_by('estado_germinacion')

            return Response({
                'polinizaciones': {
                    'total': total_polinizaciones,
                    'ultima_semana': polinizaciones_semana,
                    'ultimo_mes': polinizaciones_mes,
                    'por_estado': list(polinizaciones_por_estado),
                    'finalizadas': Polinizacion.objects.filter(
                        estado_polinizacion='FINALIZADO'
                    ).count(),
                },
                'germinaciones': {
                    'total': total_germinaciones,
                    'ultima_semana': germinaciones_semana,
                    'ultimo_mes': germinaciones_mes,
                    'por_estado': list(germinaciones_por_estado),
                    'finalizadas': Germinacion.objects.filter(
                        estado_germinacion='FINALIZADO'
                    ).count(),
                },
                'timestamp': ahora.isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo estadísticas registros: {e}")
            return Response({
                'error': 'Error obteniendo estadísticas',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def resumen_general(self, request):
        """
        Resumen general del sistema

        Combina estadísticas de modelos y registros
        """
        try:
            # Estadísticas de registros
            ahora = timezone.now()
            total_polinizaciones = Polinizacion.objects.count()
            total_germinaciones = Germinacion.objects.count()

            # Modelos
            predictor_pol = get_predictor()
            predictor_germ = get_germinacion_predictor()

            modelo_pol_ok = predictor_pol.model_loaded if predictor_pol else False
            modelo_germ_ok = predictor_germ.model_loaded if predictor_germ else False

            # Telemetría
            stats_pol = predictor_pol.telemetry_stats if modelo_pol_ok else {}
            stats_germ = predictor_germ.telemetry_stats if modelo_germ_ok else {}

            return Response({
                'estado_sistema': 'operativo',
                'registros': {
                    'polinizaciones': total_polinizaciones,
                    'germinaciones': total_germinaciones,
                    'total': total_polinizaciones + total_germinaciones,
                },
                'modelos': {
                    'polinizacion': {
                        'estado': 'operativo' if modelo_pol_ok else 'inactivo',
                        'predicciones_totales': stats_pol.get('total_predictions', 0),
                        'cache_hits': stats_pol.get('cache_hits', 0),
                    },
                    'germinacion': {
                        'estado': 'operativo' if modelo_germ_ok else 'inactivo',
                        'predicciones_totales': stats_germ.get('total_predictions', 0),
                        'cache_hits': stats_germ.get('cache_hits', 0),
                    }
                },
                'timestamp': ahora.isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo resumen general: {e}")
            return Response({
                'error': 'Error obteniendo estadísticas',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
