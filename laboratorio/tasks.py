from celery import shared_task, Task
from django.core.cache import cache
import logging

logger = logging.getLogger(__name__)


class CallbackTask(Task):
    def on_success(self, retval, task_id, args, kwargs):
        """Success callback"""
        logger.info(f"Task {task_id} completed successfully")

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Failure callback"""
        logger.error(f"Task {task_id} failed with exception: {exc}")


@shared_task(
    time_limit=3600,  # 1 hora máximo
    soft_time_limit=3500,  # Alerta a los 58 minutos
    base=CallbackTask,
    bind=True,
)
def reentrenar_modelos_task(self, modelo, user_id):
    """Task asíncrona para reentrenamiento de modelos ML"""
    from .services.reentrenamiento_service import reentrenamiento_service
    from django.contrib.auth.models import User

    try:
        usuario = User.objects.get(id=user_id)
        logger.info(f"Iniciando reentrenamiento de {modelo} por {usuario.username}")

        service = reentrenamiento_service

        if modelo == 'polinizacion':
            resultado = service.reentrenar_polinizacion()
            if resultado.get('metricas_validas'):
                from .ml.predictors.xgboost_polinizacion_predictor import reload_predictor
                reload_predictor()
                logger.info(f"Predictor de polinización recargado exitosamente (v{resultado.get('version')})")
            else:
                logger.error(f"ALERTA: Métricas de polinización inválidas, modelo NO recargado")
                resultado['advertencia'] = 'Modelo nuevo tiene métricas degradadas, usando versión anterior'

        elif modelo == 'germinacion':
            resultado = service.reentrenar_germinacion()
            if resultado.get('metricas_validas'):
                from .ml.predictors.germinacion_predictor import reload_germinacion_predictor
                reload_germinacion_predictor()
                logger.info(f"Predictor de germinación recargado exitosamente (v{resultado.get('version')})")
            else:
                logger.error(f"ALERTA: Métricas de germinación inválidas, modelo NO recargado")
                resultado['advertencia'] = 'Modelo nuevo tiene métricas degradadas, usando versión anterior'

        else:  # ambos
            resultado_pol = service.reentrenar_polinizacion()
            metricas_pol_ok = resultado_pol.get('metricas_validas', True)

            resultado_germ = service.reentrenar_germinacion()
            metricas_germ_ok = resultado_germ.get('metricas_validas', True)

            if metricas_pol_ok:
                from .ml.predictors.xgboost_polinizacion_predictor import reload_predictor
                reload_predictor()
                logger.info(f"Predictor de polinización recargado (v{resultado_pol.get('version')})")
            else:
                logger.error("ALERTA: Polinización NO recargada por métricas degradadas")

            if metricas_germ_ok:
                from .ml.predictors.germinacion_predictor import reload_germinacion_predictor
                reload_germinacion_predictor()
                logger.info(f"Predictor de germinación recargado (v{resultado_germ.get('version')})")
            else:
                logger.error("ALERTA: Germinación NO recargada por métricas degradadas")

            resultado = {'polinizacion': resultado_pol, 'germinacion': resultado_germ}

        logger.info(f"Reentrenamiento completado: {modelo}")
        return {'success': True, 'resultado': resultado, 'modelo': modelo}

    except User.DoesNotExist:
        logger.error(f"Usuario no encontrado: {user_id}")
        return {'success': False, 'error': 'Usuario no encontrado'}

    except Exception as e:
        logger.exception(f"Error en reentrenamiento de {modelo}")
        raise

    finally:
        # Limpiar lock siempre (máximo esperar 5 min si algo falla)
        cache.delete('reentrenamiento_activo')


@shared_task(
    time_limit=60,
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 3, 'countdown': 60},
)
def verificar_recordatorio_task(polinizacion_id):
    """Task asíncrona para verificar y enviar recordatorio de polinización"""
    from .models import Polinizacion
    from .services.recordatorio_service import recordatorio_service

    try:
        polinizacion = Polinizacion.objects.select_for_update(
            skip_locked=True
        ).get(id=polinizacion_id)

        enviado = recordatorio_service.verificar_y_notificar_polinizacion(polinizacion)

        if enviado:
            logger.info(f"Recordatorio enviado para polinización {polinizacion.numero}")

        return {'success': True, 'enviado': enviado, 'polinizacion_id': polinizacion_id}

    except Polinizacion.DoesNotExist:
        logger.warning(f"Polinización no encontrada: {polinizacion_id}")
        return {'success': False, 'error': 'Polinización no encontrada'}


@shared_task(
    time_limit=30,
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 2, 'countdown': 30},
)
def crear_notificacion_task(usuario_id, polinizacion_id, tipo, data=None):
    """Task asíncrona para crear notificación de polinización"""
    from django.contrib.auth.models import User
    from .models import Polinizacion
    from .services.notification_service import notification_service

    try:
        usuario = User.objects.get(id=usuario_id)
        polinizacion = Polinizacion.objects.get(id=polinizacion_id)

        notification_service.crear_notificacion_polinizacion(
            usuario=usuario,
            polinizacion=polinizacion,
            tipo=tipo
        )

        logger.info(f"Notificación creada para polinización {polinizacion.numero}")
        return {'success': True, 'polinizacion_id': polinizacion_id}

    except (User.DoesNotExist, Polinizacion.DoesNotExist) as e:
        logger.warning(f"Entidad no encontrada en notificación: {type(e).__name__}")
        return {'success': False, 'error': 'Entidad no encontrada'}


@shared_task(name='laboratorio.tasks.guardar_snapshot_diario')
def guardar_snapshot_diario():
    """Tarea periódica para guardar snapshots de estadísticas diarias"""
    from django.utils import timezone
    from datetime import date
    from .models.estadisticas_models import EstadisticasModeloSnapshot, AlertaEstadisticas
    from .ml.predictors import get_predictor, get_germinacion_predictor

    try:
        predictor_pol = get_predictor()
        predictor_germ = get_germinacion_predictor()
        hoy = timezone.now().date()

        # Snapshot Polinización
        if predictor_pol and predictor_pol.model_loaded:
            stats_pol = predictor_pol.telemetry_stats
            confianza_prom = (stats_pol['confianza_sum'] / stats_pol['total_predictions']
                            if stats_pol['total_prediction'] > 0 else 0)

            EstadisticasModeloSnapshot.objects.update_or_create(
                modelo='polinizacion',
                fecha=hoy,
                defaults={
                    'r2': 0.9563,
                    'rmse': 19.43,
                    'mae': 10.22,
                    'total_predicciones': stats_pol.get('total_predictions', 0),
                    'cache_hits': stats_pol.get('cache_hits', 0),
                    'confianza_promedio': confianza_prom,
                    'confianza_min': stats_pol.get('confianza_min', 100),
                    'confianza_max': stats_pol.get('confianza_max', 0),
                }
            )

            # Generar/Resolver alertas
            if confianza_prom < 70:
                AlertaEstadisticas.objects.get_or_create(
                    modelo='polinizacion',
                    tipo_alerta='confianza_baja',
                    estado='activa',
                    defaults={
                        'descripcion': f'Confianza: {confianza_prom:.1f}%',
                        'valor_actual': confianza_prom,
                        'valor_umbral': 70,
                    }
                )
            else:
                AlertaEstadisticas.objects.filter(
                    modelo='polinizacion',
                    tipo_alerta='confianza_baja',
                    estado='activa'
                ).update(estado='resuelta', fecha_resolucion=timezone.now())

        # Snapshot Germinación (igual)
        if predictor_germ and predictor_germ.model_loaded:
            stats_germ = predictor_germ.telemetry_stats
            confianza_prom = (stats_germ['confianza_sum'] / stats_germ['total_predictions']
                            if stats_germ['total_predictions'] > 0 else 0)

            EstadisticasModeloSnapshot.objects.update_or_create(
                modelo='germinacion',
                fecha=hoy,
                defaults={
                    'r2': 0.85,
                    'rmse': 52.0,
                    'mae': 37.0,
                    'total_predicciones': stats_germ.get('total_predictions', 0),
                    'cache_hits': stats_germ.get('cache_hits', 0),
                    'confianza_promedio': confianza_prom,
                    'confianza_min': stats_germ.get('confianza_min', 100),
                    'confianza_max': stats_germ.get('confianza_max', 0),
                }
            )

            if confianza_prom < 70:
                AlertaEstadisticas.objects.get_or_create(
                    modelo='germinacion',
                    tipo_alerta='confianza_baja',
                    estado='activa',
                    defaults={
                        'descripcion': f'Confianza: {confianza_prom:.1f}%',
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

        logger.info("Snapshots diarios guardados exitosamente")
        return {'success': True}

    except Exception as e:
        logger.exception(f"Error en guardar_snapshot_diario: {e}")
        raise


@shared_task(name='laboratorio.tasks.check_and_send_notifications')
def check_and_send_notifications():
    """Task periódica para verificar y enviar notificaciones"""
    from .models import Polinizacion
    from django.utils import timezone
    from datetime import timedelta

    try:
        logger.info("Iniciando verificación de notificaciones")

        # Obtener polinizaciones próximas a madurar
        fecha_limite = timezone.now().date() + timedelta(days=5)
        polinizaciones = Polinizacion.objects.filter(
            fechamad__lte=fecha_limite,
            estado__in=['EN_PROCESO', 'PENDIENTE']
        )

        for polinizacion in polinizaciones:
            verificar_recordatorio_task.delay(polinizacion.id)

        logger.info(f"Verificación completada: {polinizaciones.count()} polinizaciones revisadas")
        return {'success': True, 'count': polinizaciones.count()}

    except Exception as e:
        logger.exception("Error en verificación de notificaciones")
        raise


@shared_task(
    time_limit=300,  # 5 minutos máximo
    soft_time_limit=280,  # Alerta a los 4m 40s
    bind=True,
)
def generar_reporte_async_task(self, modelo, formato, filtros=None, user_id=None):
    """Task asíncrona para generar reportes (PDF/Excel)"""
    from django.contrib.auth.models import User

    try:
        if user_id:
            usuario = User.objects.get(id=user_id)
            logger.info(f"Generando reporte {modelo} ({formato}) para {usuario.username}")

        # Importar servicio de reportes
        from .services.reporte_service import ReporteService
        service = ReporteService()

        if modelo == 'polinizaciones':
            resultado = service.generar_reporte_polinizaciones(formato, filtros)
        elif modelo == 'germinaciones':
            resultado = service.generar_reporte_germinaciones(formato, filtros)
        else:
            raise ValueError(f"Modelo inválido: {modelo}")

        logger.info(f"Reporte generado exitosamente: {modelo} ({formato})")
        return {
            'success': True,
            'mensaje': 'Reporte generado exitosamente',
            'modelo': modelo,
            'formato': formato,
            'archivo': resultado
        }

    except Exception as e:
        logger.exception(f"Error generando reporte {modelo} ({formato})")
        raise


@shared_task(
    time_limit=60,
    soft_time_limit=55,
    bind=True,
)
def exportar_datos_async_task(self, modelo, formato, user_id=None):
    """Task asíncrona para exportar datos (CSV)"""
    from django.contrib.auth.models import User

    try:
        if user_id:
            usuario = User.objects.get(id=user_id)
            logger.info(f"Exportando {modelo} ({formato}) para {usuario.username}")

        from .services.export_service import ExportService
        service = ExportService()

        if modelo == 'polinizaciones':
            resultado = service.exportar_polinizaciones(formato)
        elif modelo == 'germinaciones':
            resultado = service.exportar_germinaciones(formato)
        else:
            raise ValueError(f"Modelo inválido: {modelo}")

        logger.info(f"Exportación completada: {modelo} ({formato})")
        return {
            'success': True,
            'mensaje': 'Exportación completada',
            'modelo': modelo,
            'formato': formato,
            'archivo': resultado
        }

    except Exception as e:
        logger.exception(f"Error exportando {modelo} ({formato})")
        raise
