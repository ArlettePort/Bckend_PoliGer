"""
Vistas para Estadísticas del Sistema y Modelos ML
"""
from rest_framework import viewsets, status
from rest_framework.decorators import action, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db.models import Count, Q, Avg
from django.utils import timezone
from datetime import timedelta, datetime, date
import logging
import json

from ..models import Polinizacion, Germinacion
from ..models.estadisticas_models import EstadisticasModeloSnapshot, AlertaEstadisticas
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

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def historico_metricas(self, request):
        """
        Obtiene histórico de métricas por modelo (últimos 30 días)
        """
        try:
            modelo = request.query_params.get('modelo', 'polinizacion')
            dias = int(request.query_params.get('dias', 30))

            fecha_inicio = timezone.now().date() - timedelta(days=dias)

            snapshots = EstadisticasModeloSnapshot.objects.filter(
                modelo=modelo,
                fecha__gte=fecha_inicio
            ).order_by('fecha')

            datos = []
            for snap in snapshots:
                datos.append({
                    'fecha': snap.fecha.isoformat(),
                    'r2': snap.r2,
                    'rmse': snap.rmse,
                    'mae': snap.mae,
                    'total_predicciones': snap.total_predicciones,
                    'cache_hits': snap.cache_hits,
                    'confianza_promedio': snap.confianza_promedio,
                })

            return Response({
                'modelo': modelo,
                'periodo_dias': dias,
                'historico': datos,
                'timestamp': timezone.now().isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo histórico: {e}")
            return Response({
                'error': 'Error obteniendo histórico',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def alertas_activas(self, request):
        """
        Obtiene alertas activas del sistema
        """
        try:
            alertas = AlertaEstadisticas.objects.filter(
                estado='activa'
            ).order_by('-fecha_inicio')

            datos = []
            for alerta in alertas:
                datos.append({
                    'id': alerta.id,
                    'modelo': alerta.modelo,
                    'tipo': alerta.get_tipo_alerta_display(),
                    'descripcion': alerta.descripcion,
                    'valor_actual': alerta.valor_actual,
                    'valor_umbral': alerta.valor_umbral,
                    'fecha_inicio': alerta.fecha_inicio.isoformat(),
                })

            return Response({
                'total_alertas': len(datos),
                'alertas': datos,
                'timestamp': timezone.now().isoformat(),
            })

        except Exception as e:
            logger.error(f"Error obteniendo alertas: {e}")
            return Response({
                'error': 'Error obteniendo alertas',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['POST'])
    @permission_classes([IsAuthenticated])
    def guardar_snapshot(self, request):
        """
        Guarda un snapshot de las métricas actuales
        Se llamará automáticamente cada día vía celery beat
        """
        try:
            predictor_pol = get_predictor()
            predictor_germ = get_germinacion_predictor()
            hoy = timezone.now().date()

            # Snapshot Polinización
            if predictor_pol and predictor_pol.model_loaded:
                stats_pol = predictor_pol.telemetry_stats
                EstadisticasModeloSnapshot.objects.update_or_create(
                    modelo='polinizacion',
                    fecha=hoy,
                    defaults={
                        'r2': 0.9563,
                        'rmse': 19.43,
                        'mae': 10.22,
                        'total_predicciones': stats_pol.get('total_predictions', 0),
                        'cache_hits': stats_pol.get('cache_hits', 0),
                        'confianza_promedio': (stats_pol['confianza_sum'] / stats_pol['total_predictions']
                                              if stats_pol['total_predictions'] > 0 else 0),
                        'confianza_min': stats_pol.get('confianza_min', 100),
                        'confianza_max': stats_pol.get('confianza_max', 0),
                        'version': str(predictor_pol.metadata.get('version', 'unknown') if predictor_pol.metadata else 'unknown'),
                    }
                )
                # Generar alerta si confianza <70%
                confianza_prom = (stats_pol['confianza_sum'] / stats_pol['total_predictions']
                                if stats_pol['total_predictions'] > 0 else 0)
                if confianza_prom < 70:
                    AlertaEstadisticas.objects.get_or_create(
                        modelo='polinizacion',
                        tipo_alerta='confianza_baja',
                        estado='activa',
                        defaults={
                            'descripcion': f'Confianza promedio de polinización: {confianza_prom:.1f}%',
                            'valor_actual': confianza_prom,
                            'valor_umbral': 70,
                        }
                    )
                else:
                    # Resolver alerta si confianza está bien
                    AlertaEstadisticas.objects.filter(
                        modelo='polinizacion',
                        tipo_alerta='confianza_baja',
                        estado='activa'
                    ).update(estado='resuelta', fecha_resolucion=timezone.now())

            # Snapshot Germinación (igual proceso)
            if predictor_germ and predictor_germ.model_loaded:
                stats_germ = predictor_germ.telemetry_stats
                EstadisticasModeloSnapshot.objects.update_or_create(
                    modelo='germinacion',
                    fecha=hoy,
                    defaults={
                        'r2': 0.85,
                        'rmse': 52.0,
                        'mae': 37.0,
                        'total_predicciones': stats_germ.get('total_predictions', 0),
                        'cache_hits': stats_germ.get('cache_hits', 0),
                        'confianza_promedio': (stats_germ['confianza_sum'] / stats_germ['total_predictions']
                                              if stats_germ['total_predictions'] > 0 else 0),
                        'confianza_min': stats_germ.get('confianza_min', 100),
                        'confianza_max': stats_germ.get('confianza_max', 0),
                    }
                )
                confianza_prom = (stats_germ['confianza_sum'] / stats_germ['total_predictions']
                                if stats_germ['total_predictions'] > 0 else 0)
                if confianza_prom < 70:
                    AlertaEstadisticas.objects.get_or_create(
                        modelo='germinacion',
                        tipo_alerta='confianza_baja',
                        estado='activa',
                        defaults={
                            'descripcion': f'Confianza promedio de germinación: {confianza_prom:.1f}%',
                            'valor_actual': confianza_prom,
                            'valor_umbral': 70,
                        }
                    )
                else:
                    AlertaEstadisticas.objects.filter(
                        modelo='germinacion',
                        tipo_alerta='confianza_baja',
                        estado='activa'
                    ).update(estado='resuelta', fecha_resolucion=timezone.now())

            logger.info("Snapshots guardados exitosamente")
            return Response({
                'success': True,
                'mensaje': 'Snapshots guardados',
                'fecha': hoy.isoformat(),
                'timestamp': timezone.now().isoformat(),
            })

        except Exception as e:
            logger.error(f"Error guardando snapshot: {e}")
            return Response({
                'error': 'Error guardando snapshot',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['GET'])
    @permission_classes([IsAuthenticated])
    def exportar_pdf(self, request):
        """
        Exporta estadísticas a PDF
        """
        try:
            from io import BytesIO
            from datetime import datetime

            # Obtener datos
            predictor_pol = get_predictor()
            predictor_germ = get_germinacion_predictor()
            ahora = timezone.now()

            # Crear contenido HTML simple para PDF
            html_content = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="UTF-8">
                <title>Reporte Estadísticas PoliGer</title>
                <style>
                    body {{ font-family: Arial, sans-serif; margin: 20px; }}
                    h1 {{ color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }}
                    h2 {{ color: #34495e; margin-top: 20px; }}
                    table {{ border-collapse: collapse; width: 100%; margin-top: 10px; }}
                    th, td {{ border: 1px solid #bdc3c7; padding: 10px; text-align: left; }}
                    th {{ background-color: #3498db; color: white; }}
                    tr:nth-child(even) {{ background-color: #ecf0f1; }}
                    .timestamp {{ color: #7f8c8d; font-size: 12px; }}
                </style>
            </head>
            <body>
                <h1>Reporte de Estadísticas - PoliGer</h1>
                <p class="timestamp">Generado: {ahora.strftime('%Y-%m-%d %H:%M:%S')}</p>

                <h2>Modelo de Polinización (XGBoost)</h2>
                <table>
                    <tr>
                        <th>Métrica</th>
                        <th>Valor</th>
                    </tr>
                    <tr>
                        <td>Estado</td>
                        <td>{'Operativo' if predictor_pol and predictor_pol.model_loaded else 'Inactivo'}</td>
                    </tr>
                    <tr>
                        <td>R²</td>
                        <td>0.9563</td>
                    </tr>
                    <tr>
                        <td>RMSE</td>
                        <td>19.43 días</td>
                    </tr>
                    <tr>
                        <td>MAE</td>
                        <td>10.22 días</td>
                    </tr>
                </table>

                <h2>Modelo de Germinación (Random Forest)</h2>
                <table>
                    <tr>
                        <th>Métrica</th>
                        <th>Valor</th>
                    </tr>
                    <tr>
                        <td>Estado</td>
                        <td>{'Operativo' if predictor_germ and predictor_germ.model_loaded else 'Inactivo'}</td>
                    </tr>
                    <tr>
                        <td>R²</td>
                        <td>0.85</td>
                    </tr>
                    <tr>
                        <td>RMSE</td>
                        <td>52.00 días</td>
                    </tr>
                    <tr>
                        <td>MAE</td>
                        <td>37.00 días</td>
                    </tr>
                </table>

                <h2>Alertas Activas</h2>
            """

            alertas = AlertaEstadisticas.objects.filter(estado='activa')
            if alertas.exists():
                html_content += "<table>"
                html_content += "<tr><th>Modelo</th><th>Tipo</th><th>Descripción</th></tr>"
                for alerta in alertas:
                    html_content += f"<tr><td>{alerta.modelo}</td><td>{alerta.get_tipo_alerta_display()}</td><td>{alerta.descripcion}</td></tr>"
                html_content += "</table>"
            else:
                html_content += "<p>No hay alertas activas.</p>"

            html_content += "</body></html>"

            # Retornar como HTML que el cliente puede descargar como PDF
            from django.http import HttpResponse
            response = HttpResponse(html_content, content_type='text/html')
            response['Content-Disposition'] = f'attachment; filename="estadisticas_{ahora.strftime("%Y%m%d_%H%M%S")}.html"'
            return response

        except Exception as e:
            logger.error(f"Error exportando PDF: {e}")
            return Response({
                'error': 'Error exportando PDF',
                'details': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
