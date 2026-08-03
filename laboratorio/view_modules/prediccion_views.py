"""
Vistas para predicciones y alertas
"""
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import UserRateThrottle
from ..permissions import IsAdministrator
from rest_framework.response import Response
from django.http import JsonResponse
from django.db import transaction
from django.db.models.expressions import RawSQL
from datetime import datetime, timedelta
import logging

from ..models import Polinizacion, Germinacion
from ..serializers import PolinizacionSerializer
from ..services.prediccion_service import prediccion_service
from ..permissions import require_germinacion_access, require_polinizacion_access
from ..rate_limiting import ExpensiveOperationThrottle

logger = logging.getLogger(__name__)

# Throttles personalizados para operaciones sensibles
class ReentrenamientoThrottle(ExpensiveOperationThrottle):
    """Throttle para reentrenamiento: máximo 1 por hora (más restrictivo)"""
    scope = 'reentrenamiento'
    rate = '1/hour'

class ConteosReentrenamientoThrottle(UserRateThrottle):
    scope = 'conteos_reentrenamiento'
    rate = '60/hour'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@require_germinacion_access('view')
def prediccion_germinacion(request):
    """Predicción de germinación (requiere acceso a germinaciones)"""
    try:
        logger.info(f"Calculando predicción de germinación para usuario: {request.user.username}")
        
        resultado = prediccion_service.calcular_prediccion_germinacion(request.data)
        
        logger.info("Predicción de germinación calculada exitosamente")
        return Response(resultado)
        
    except Exception as e:
        logger.exception(f"Error en predicción de germinación")
        return Response(
            {'error': 'Error procesando tu solicitud. Intenta de nuevo más tarde.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@require_polinizacion_access('view')
def prediccion_polinizacion(request):
    """Predicción de polinización (requiere acceso a polinizaciones)"""
    try:
        logger.info(f"Calculando predicción de polinización para usuario: {request.user.username}")
        
        resultado = prediccion_service.calcular_prediccion_polinizacion(request.data)
        
        logger.info("Predicción de polinización calculada exitosamente")
        return Response(resultado)
        
    except Exception as e:
        logger.error(f"Error en predicción de polinización: {e}")
        return Response(
            {'error': f'Error en predicción: {str(e)}'},
            status=500
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def prediccion_completa(request):
    """Predicción completa (germinación + polinización)"""
    try:
        logger.info(f"Calculando predicción completa para usuario: {request.user.username}")
        
        # Calcular ambas predicciones
        prediccion_germ = prediccion_service.calcular_prediccion_germinacion(request.data)
        prediccion_pol = prediccion_service.calcular_prediccion_polinizacion(request.data)
        
        resultado = {
            'germinacion': prediccion_germ,
            'polinizacion': prediccion_pol,
            'timestamp': datetime.now().isoformat(),
            'usuario': request.user.username
        }
        
        logger.info("Predicción completa calculada exitosamente")
        return Response(resultado)
        
    except Exception as e:
        logger.error(f"Error en predicción completa: {e}")
        return Response(
            {'error': f'Error en predicción: {str(e)}'},
            status=500
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def predicciones_alertas(request):
    """Obtiene predicciones para mostrar alertas filtradas por usuario responsable"""
    try:
        user = request.user
        logger.info(f"Obteniendo alertas para usuario: {user.username}")
        
        # Obtener polinizaciones del usuario que necesitan atención
        fecha_limite = datetime.now().date() + timedelta(days=30)
        
        # Filtrar por usuario (creado_por o responsable)
        from django.db.models import Q
        
        polinizaciones_alertas = Polinizacion.objects.filter(
            fechamad__lte=fecha_limite,
            estado__in=['EN_PROCESO', 'PENDIENTE']
        ).filter(
            Q(creado_por=user) | 
            Q(responsable__icontains=user.username) |
            Q(responsable__icontains=f"{user.first_name} {user.last_name}".strip())
        ).order_by('fechamad')
        
        alertas = []
        for pol in polinizaciones_alertas:
            dias_restantes = (pol.fechamad - datetime.now().date()).days if pol.fechamad else None
            
            alertas.append({
                'id': pol.numero,
                'codigo': pol.codigo,
                'tipo': 'polinizacion',
                'mensaje': f'Polinización {pol.codigo} lista para cosecha',
                'dias_restantes': dias_restantes,
                'fecha_estimada': pol.fechamad.isoformat() if pol.fechamad else None,
                'prioridad': 'alta' if dias_restantes and dias_restantes <= 7 else 'media',
                'datos': PolinizacionSerializer(pol).data
            })
        
        logger.info(f"Encontradas {len(alertas)} alertas para el usuario")
        return Response({
            'alertas': alertas,
            'total': len(alertas),
            'usuario': user.username
        })
        
    except Exception as e:
        logger.error(f"Error obteniendo alertas: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def cambiar_estado_polinizacion(request, pk):
    """Cambia el estado de una polinización desde las alertas (TRANSACCIÓN ATÓMICA)"""
    try:
        polinizacion = Polinizacion.objects.get(numero=pk)
        nuevo_estado = request.data.get('estado')
        
        if not nuevo_estado:
            return Response(
                {'error': 'El campo estado es requerido'}, 
                status=400
            )
        
        # Validar que el estado sea válido
        estados_validos = [choice[0] for choice in Polinizacion.ESTADOS_POLINIZACION]
        if nuevo_estado not in estados_validos:
            return Response(
                {'error': f'Estado inválido. Estados válidos: {", ".join(estados_validos)}'}, 
                status=400
            )
        
        estado_anterior = polinizacion.estado
        polinizacion.estado = nuevo_estado
        polinizacion.save()
        
        # Crear notificación de cambio de estado
        try:
            from ..services import NotificationService
            notification_service = NotificationService()
            notification_service.crear_notificacion_polinizacion(
                usuario=request.user,
                polinizacion=polinizacion,
                tipo='ESTADO_POLINIZACION_ACTUALIZADO'
            )
        except Exception as e:
            logger.warning(f"Error al crear notificación: {e}")
        
        logger.info(f"Estado de polinización {pk} actualizado de {estado_anterior} a {nuevo_estado}")
        
        return Response({
            'mensaje': f'Estado de polinización actualizado de "{estado_anterior}" a "{nuevo_estado}"',
            'polinizacion': PolinizacionSerializer(polinizacion).data
        })
        
    except Polinizacion.DoesNotExist:
        return Response(
            {'error': 'Polinización no encontrada'}, 
            status=404
        )
    except Exception as e:
        logger.exception(f"Error cambiando estado de polinización {pk}")
        return Response(
            {'error': 'Error actualizando polinización. Intenta de nuevo más tarde.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def estadisticas_modelos(request):
    """Estadísticas de modelos de predicción (info real del modelo cargado)"""
    try:
        from ..services.ml_polinizacion_service import ml_polinizacion_service
        from ..services.ml_prediccion_service import ml_prediccion_service

        info_polinizacion = ml_polinizacion_service.get_model_info() or {}
        info_germinacion = ml_prediccion_service.get_model_info() or {}

        estadisticas = {
            'modelo_polinizacion': info_polinizacion,
            'modelo_germinacion': info_germinacion,
        }

        return Response(estadisticas)

    except Exception as e:
        logger.exception(f"Error obteniendo estadísticas de modelos: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
@require_germinacion_access('view')
def especies_promedios_germinacion(request):
    """
    Obtiene promedios históricos de germinación por especie
    Requiere acceso a germinaciones
    """
    try:
        logger.info(f"Usuario {request.user.username} consultando promedios de especies")

        # Obtener promedios del servicio
        promedios = prediccion_service.especies_promedios

        # Opcional: filtrar por especie específica
        especie_filtro = request.GET.get('especie', None)
        if especie_filtro:
            if especie_filtro in promedios:
                return Response({
                    'especie': especie_filtro,
                    'datos': promedios[especie_filtro]
                })
            else:
                return Response(
                    {'error': f'No hay datos históricos para la especie "{especie_filtro}"'},
                    status=404
                )

        # Convertir a lista ordenada por promedio de días
        especies_list = []
        for especie, datos in promedios.items():
            especies_list.append({
                'especie': especie,
                **datos
            })

        # Ordenar por número de registros (más confiables primero)
        especies_list.sort(key=lambda x: x['num_registros'], reverse=True)

        return Response({
            'total_especies': len(especies_list),
            'especies': especies_list,
            'mensaje': f'Se encontraron promedios históricos para {len(especies_list)} especies',
            'fuente': 'datos_historicos_csv'
        })

    except Exception as e:
        logger.error(f"Error obteniendo promedios de especies: {e}")
        return Response({'error': str(e)}, status=500)


# =============================================================================
# PREDICCIÓN CON ML (XGBoost)
# =============================================================================

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@require_polinizacion_access('view')
def prediccion_polinizacion_ml(request):
    """
    Predicción de DIAS_MADURACION usando XGBoost
    Endpoint mejorado que usa el modelo de Machine Learning entrenado

    Requiere acceso a polinizaciones

    Request body:
        {
            "fechapol": "2024-01-15",
            "genero": "Cattleya",
            "especie": "Cattleya maxima",
            "ubicacion": "Vivero 1",
            "responsable": "Usuario Ejemplo",
            "Tipo": "SELF",
            "cantidad": 3,
            "disponible": 1
        }

    Response:
        {
            "dias_estimados": 120,
            "fecha_polinizacion": "2024-01-15",
            "fecha_estimada_maduracion": "2024-05-14",
            "confianza": 85.0,
            "nivel_confianza": "alta",
            "metodo": "XGBoost",
            "modelo": "polinizacion.joblib",
            ...
        }
    """
    try:
        # USAR NUEVO PREDICTOR XGBOOST
        from ..ml.predictors import get_predictor

        logger.info(f"Usuario {request.user.username} solicitando prediccion de polinizacion (XGBoost): especie={request.data.get('especie')}, tipo={request.data.get('Tipo')}")

        # Validar campos requeridos
        required_fields = ['fechapol', 'genero', 'especie', 'ubicacion', 'responsable', 'Tipo', 'cantidad', 'disponible']
        missing_fields = [field for field in required_fields if field not in request.data]

        if missing_fields:
            logger.warning(f"Campos faltantes: {missing_fields}")
            return Response({
                'error': 'Datos de entrada inválidos',
                'details': {field: ['Este campo es requerido'] for field in missing_fields}
            }, status=400)

        # Validar tipos y rangos de datos
        try:
            InputValidator.validate_date(request.data.get('fechapol'), 'fechapol')
            InputValidator.validate_string(request.data.get('genero'), 'genero', min_length=1, max_length=100)
            InputValidator.validate_string(request.data.get('especie'), 'especie', min_length=1, max_length=200)
            InputValidator.validate_string(request.data.get('ubicacion'), 'ubicacion', min_length=1, max_length=100)
            InputValidator.validate_string(request.data.get('responsable'), 'responsable', min_length=1, max_length=100)
            InputValidator.validate_choice(request.data.get('Tipo'), 'Tipo', ['SELF', 'HYBRID', 'SIBLING', 'HIBRIDO', 'SIBBLING'])
            InputValidator.validate_integer(request.data.get('cantidad'), 'cantidad', min=1, max=10000)
            InputValidator.validate_integer(request.data.get('disponible'), 'disponible', min=0, max=1)
        except DjangoValidationError as e:
            logger.warning(f"Validación de entrada falló: {e}")
            return Response({
                'error': 'Datos de entrada inválidos',
                'details': str(e)
            }, status=400)

        # Obtener predictor (singleton)
        predictor = get_predictor()

        # Verificar que el modelo esté cargado
        if not predictor.model_loaded:
            logger.error("Modelo XGBoost no está cargado")
            return Response({
                'error': 'Modelo de predicción no disponible',
                'details': 'El modelo XGBoost no pudo ser cargado. Verifique los archivos del modelo.',
                'codigo': 'MODEL_NOT_LOADED'
            }, status=503)

        try:
            # Realizar predicción usando el nuevo predictor XGBoost
            logger.info("Llamando a XGBoostPolinizacionPredictor.predecir()...")

            resultado = predictor.predecir(
                fechapol=request.data['fechapol'],
                genero=request.data['genero'],
                especie=request.data['especie'],
                ubicacion=request.data['ubicacion'],
                responsable=request.data['responsable'],
                tipo=request.data['Tipo'],
                cantidad=request.data.get('cantidad', 1),
                disponible=request.data.get('disponible', 1)
            )

            logger.info(
                "Prediccion XGBoost exitosa: %s dias, confianza %s%%, features %s, categorias_nuevas %s",
                resultado['dias_estimados'],
                resultado['confianza'],
                resultado['features_count'],
                resultado.get('categorias_nuevas', 0)
            )

            return Response(resultado, status=200)

        except ValueError as e:
            logger.error("ValueError en prediccion XGBoost: %s", e)
            logger.exception(e)
            return Response({
                'error': 'Error de valor en predicción',
                'details': str(e),
                'codigo': 'INVALID_VALUE',
                'tipo': 'ValueError'
            }, status=400)

        except KeyError as e:
            logger.error("KeyError en prediccion XGBoost, clave faltante: %s", e)
            logger.exception(e)
            return Response({
                'error': 'Error de datos faltantes',
                'details': f'Campo requerido faltante: {str(e)}',
                'codigo': 'MISSING_FIELD',
                'tipo': 'KeyError'
            }, status=400)

        except Exception as e:
            logger.error("Error inesperado en prediccion XGBoost [%s]: %s", type(e).__name__, e)
            logger.exception(e)
            return Response({
                'error': 'Error inesperado durante la predicción',
                'details': str(e),
                'error_type': type(e).__name__,
                'codigo': 'UNEXPECTED_ERROR'
            }, status=500)

    except Exception as e:
        logger.error(f"Error inesperado en prediccion ML: {e}")
        logger.exception(e)
        return Response({
            'error': 'Error inesperado en la predicción',
            'details': str(e),
            'codigo': 'INTERNAL_ERROR'
        }, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def model_info(request):
    """
    Obtiene información sobre el modelo de predicción de polinización

    Response:
        {
            "loaded": true,
            "model_type": "XGBRegressor",
            "n_features": 17,
            "features": [...],
            "categorical_columns": [...],
            ...
        }
    """
    try:
        from ..ml.predictors.pollination_predictor import pollination_predictor

        logger.info(f"Usuario {request.user.username} consultando información del modelo")

        info = pollination_predictor.get_model_info()

        return Response(info, status=200)

    except Exception as e:
        logger.error(f"Error obteniendo información del modelo: {e}")
        return Response({
            'error': 'Error obteniendo información del modelo',
            'details': str(e)
        }, status=500)


# =============================================================================
# PREDICCIÓN DE GERMINACIÓN CON ML (Random Forest)
# =============================================================================

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@require_germinacion_access('view')
def prediccion_germinacion_ml(request):
    """
    Predicción de DIAS_GERMINACION usando Random Forest
    Endpoint que usa el modelo Random Forest entrenado con pipeline estructurado

    Requiere acceso a germinaciones

    Request body:
        {
            "fecha_siembra": "2024-12-04",
            "especie": "Phragmipedium kovachii",
            "clima": "IC",
            "estado_capsula": "Cerrada",
            "s_stock": 10,
            "c_solic": 2,
            "dispone": 1
        }

    Response:
        {
            "dias_estimados": 87,
            "fecha_estimada_germinacion": "2025-03-01",
            "confianza": 85,
            "nivel_confianza": "alta",
            "modelo": "Random Forest",
            "detalles": {
                "especie_agrupada": "Phragmipedium kovachii",
                "especie_original": "Phragmipedium kovachii",
                "clima": "IC",
                "estado_capsula": "Cerrada",
                "features_usadas": 129
            }
        }
    """
    try:
        # USAR PREDICTOR RANDOM FOREST
        from ..ml.predictors import get_germinacion_predictor

        logger.info(f"Usuario {request.user.username} solicitando prediccion de germinacion (Random Forest): especie={request.data.get('especie')}, clima={request.data.get('clima')}")

        # Validar campos requeridos
        required_fields = ['fecha_siembra', 'especie', 'clima', 'estado_capsula']
        missing_fields = [field for field in required_fields if field not in request.data]

        if missing_fields:
            logger.warning(f"Campos faltantes: {missing_fields}")
            return Response({
                'error': 'Datos de entrada invalidos',
                'details': {field: ['Este campo es requerido'] for field in missing_fields}
            }, status=400)

        # Validar tipos y rangos de datos
        try:
            InputValidator.validate_date(request.data.get('fecha_siembra'), 'fecha_siembra')
            InputValidator.validate_string(request.data.get('especie'), 'especie', min_length=1, max_length=200)
            InputValidator.validate_choice(request.data.get('clima'), 'clima', ['I', 'IC', 'IW', 'W', 'Cool', 'Intermedio', 'Warm'])
            InputValidator.validate_choice(request.data.get('estado_capsula'), 'estado_capsula', ['Abierta', 'Cerrada', 'Semiabiert', 'Semiabierta'])
            InputValidator.validate_integer(request.data.get('s_stock', 0), 's_stock', min=0, max=100000)
            InputValidator.validate_integer(request.data.get('c_solic', 0), 'c_solic', min=0, max=100000)
            InputValidator.validate_integer(request.data.get('dispone', 0), 'dispone', min=0, max=1)
        except DjangoValidationError as e:
            logger.warning(f"Validación de entrada falló: {e}")
            return Response({
                'error': 'Datos de entrada inválidos',
                'details': str(e)
            }, status=400)

        # Obtener predictor (singleton)
        predictor = get_germinacion_predictor()

        # Verificar que el modelo esté cargado
        if not predictor.model_loaded:
            logger.error("Modelo Random Forest de germinacion no esta cargado")
            return Response({
                'error': 'Modelo de prediccion no disponible',
                'details': 'El modelo Random Forest no pudo ser cargado. Verifique los archivos del modelo.',
                'codigo': 'MODEL_NOT_LOADED'
            }, status=503)

        try:
            # Realizar predicción usando el predictor Random Forest
            logger.info("Llamando a GerminacionPredictor.predict_dias_germinacion()...")

            resultado = predictor.predict_dias_germinacion(
                fecha_siembra=request.data['fecha_siembra'],
                especie=request.data['especie'],
                clima=request.data['clima'],
                estado_capsula=request.data['estado_capsula'],
                s_stock=request.data.get('s_stock', 0),
                c_solic=request.data.get('c_solic', 0),
                dispone=request.data.get('dispone', 0)
            )
            logger.info("PREDICCION EXITOSA - RANDOM FOREST GERMINACION")
            logger.info(f"Dias estimados: {resultado['dias_estimados']} dias")
            logger.info(f"Fecha estimada: {resultado['fecha_estimada_germinacion']}")
            logger.info(f"Confianza: {resultado['confianza']}%")
            logger.info(f"Features usadas: {resultado['detalles']['features_usadas']}")
            logger.info(f"Especie agrupada: {resultado['detalles']['especie_agrupada']}")

            return Response(resultado, status=200)

        except ValueError as e:
            logger.error("ERROR: VALOR INVALIDO (ValueError)")
            logger.error(f"Mensaje: {e}")
            logger.exception(e)
            return Response({
                'error': 'Error de valor en prediccion',
                'details': str(e),
                'codigo': 'INVALID_VALUE',
                'tipo': 'ValueError'
            }, status=400)

        except KeyError as e:
            logger.error("ERROR: CLAVE FALTANTE (KeyError)")
            logger.error(f"Clave faltante: {e}")
            logger.exception(e)
            return Response({
                'error': 'Error de datos faltantes',
                'details': f'Campo requerido faltante: {str(e)}',
                'codigo': 'MISSING_FIELD',
                'tipo': 'KeyError'
            }, status=400)

        except Exception as e:
            # Error en el pipeline del modelo (alineación, procesamiento, etc.)
            logger.error("ERROR EN PIPELINE DEL MODELO")
            logger.error(f"Tipo: {type(e).__name__}")
            logger.error(f"Mensaje: {e}")
            logger.exception(e)
            return Response({
                'error': 'Error en el pipeline de prediccion',
                'details': str(e),
                'error_type': type(e).__name__,
                'codigo': 'PIPELINE_ERROR',
                'mensaje': 'Ocurrio un error durante el procesamiento de los datos o la alineacion de features'
            }, status=500)

    except Exception as e:
        logger.error(f"Error inesperado en prediccion ML de germinacion: {e}")
        logger.exception(e)
        return Response({
            'error': 'Error inesperado en la prediccion',
            'details': str(e),
            'codigo': 'INTERNAL_ERROR'
        }, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def germinacion_model_info(request):
    """
    Obtiene información sobre el modelo de predicción de germinación

    Response:
        {
            "loaded": true,
            "model_type": "RandomForestRegressor",
            "n_features": 129,
            "top_especies": 100,
            "encoding": "One-Hot",
            "scaler": "RobustScaler",
            ...
        }
    """
    try:
        from ..ml.predictors import get_germinacion_predictor

        logger.info(f"Usuario {request.user.username} consultando informacion del modelo de germinacion")

        predictor = get_germinacion_predictor()

        if not predictor.model_loaded:
            return Response({
                'loaded': False,
                'error': 'Modelo no cargado'
            }, status=503)

        info = {
            'loaded': True,
            'model_type': 'RandomForestRegressor',
            'n_features': len(predictor.feature_order) if predictor.feature_order else 0,
            'n_numeric_features': len(predictor.numeric_cols) if predictor.numeric_cols else 0,
            'top_especies': len(predictor.top_especies) if predictor.top_especies else 0,
            'categorical_features': predictor.categorical_features if predictor.categorical_features else [],
            'numerical_features': predictor.numerical_features if predictor.numerical_features else [],
            'encoding': 'One-Hot',
            'scaler': 'RobustScaler',
            'pipeline_steps': [
                '1. Feature Engineering (temporales, ciclicas, derivadas)',
                '2. One-Hot Encoding',
                '3. Feature Alignment',
                '4. Normalization + Prediction'
            ],
            'metricas': {
                'RMSE': '~52 dias',
                'MAE': '~37 dias',
                'R2': '~0.85'
            }
        }

        return Response(info, status=200)

    except Exception as e:
        logger.error(f"Error obteniendo informacion del modelo de germinacion: {e}")
        return Response({
            'error': 'Error obteniendo informacion del modelo',
            'details': str(e)
        }, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def germinaciones_validadas(request):
    """
    Obtiene germinaciones con predicciones que han sido validadas
    (tienen tanto prediccion_fecha_estimada como fecha_germinacion reales).
    """
    try:
        precision_minima = request.GET.get('precision_minima')
        desde = request.GET.get('desde')
        hasta = request.GET.get('hasta')

        queryset = Germinacion.objects.filter(
            prediccion_fecha_estimada__isnull=False,
            fecha_germinacion__isnull=False
        ).select_related('creado_por').order_by('-fecha_germinacion')

        if desde:
            queryset = queryset.filter(fecha_germinacion__gte=desde)
        if hasta:
            queryset = queryset.filter(fecha_germinacion__lte=hasta)

        # Filtrar por precision_minima en la DB (PostgreSQL)
        if precision_minima:
            queryset = queryset.annotate(
                precision_calc=RawSQL(
                    "GREATEST(0.0, CASE WHEN prediccion_dias_estimados > 0 "
                    "THEN 100.0 - ABS(EXTRACT(epoch FROM (fecha_germinacion - prediccion_fecha_estimada)) / 86400.0) "
                    "/ prediccion_dias_estimados * 100.0 "
                    "ELSE 100.0 - ABS(EXTRACT(epoch FROM (fecha_germinacion - prediccion_fecha_estimada)) / 86400.0) * 2.0 "
                    "END)",
                    []
                )
            ).filter(precision_calc__gte=float(precision_minima))

        germinaciones_data = []
        for g in queryset:
            diferencia_dias = abs((g.fecha_germinacion - g.prediccion_fecha_estimada).days)
            dias_predichos = g.prediccion_dias_estimados or 1
            precision = max(0.0, 100 - (diferencia_dias / dias_predichos * 100)) if dias_predichos > 0 else max(0.0, 100 - diferencia_dias * 2)

            germinaciones_data.append({
                'id': g.id,
                'codigo': g.codigo,
                'especie_variedad': g.especie_variedad,
                'genero': g.genero,
                'fecha_siembra': g.fecha_siembra,
                'fecha_germinacion_real': g.fecha_germinacion,
                'fecha_germinacion_predicha': g.prediccion_fecha_estimada,
                'dias_reales': (g.fecha_germinacion - g.fecha_siembra).days if g.fecha_siembra else None,
                'dias_predichos': g.prediccion_dias_estimados,
                'diferencia_dias': diferencia_dias,
                'precision': round(precision, 1),
                'confianza_modelo': float(g.prediccion_confianza) if g.prediccion_confianza else None,
                'clima': g.clima,
            })

        precision_promedio = (
            sum(d['precision'] for d in germinaciones_data) / len(germinaciones_data)
            if germinaciones_data else 0
        )

        return Response({
            'total': len(germinaciones_data),
            'precision_promedio': round(precision_promedio, 1),
            'germinaciones': germinaciones_data
        })

    except Exception as e:
        logger.error(f"Error obteniendo germinaciones validadas: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def exportar_reentrenamiento_germinacion(request):
    """
    Exporta datos de germinaciones validadas para reentrenamiento del modelo ML.
    Retorna un archivo CSV con todos los datos necesarios.
    """
    try:
        import csv
        from django.http import HttpResponse
        from datetime import datetime as dt

        queryset = Germinacion.objects.filter(
            fecha_siembra__isnull=False,
            fecha_germinacion__isnull=False,
            especie_variedad__isnull=False
        ).order_by('-fecha_germinacion')

        response = HttpResponse(content_type='text/csv; charset=utf-8')
        filename = f"reentrenamiento_germinacion_{dt.now().strftime('%Y%m%d_%H%M%S')}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response.write('\ufeff')  # BOM para Excel

        writer = csv.writer(response)
        writer.writerow([
            'especie', 'genero', 'clima', 'tipo_polinizacion',
            'fecha_siembra', 'fecha_germinacion', 'dias_reales',
            'prediccion_dias', 'prediccion_confianza', 'prediccion_tipo'
        ])

        for g in queryset:
            dias_reales = (g.fecha_germinacion - g.fecha_siembra).days if g.fecha_siembra else ''
            writer.writerow([
                g.especie_variedad or '',
                g.genero or '',
                g.clima or 'I',
                g.tipo_polinizacion or '',
                g.fecha_siembra.strftime('%Y-%m-%d') if g.fecha_siembra else '',
                g.fecha_germinacion.strftime('%Y-%m-%d') if g.fecha_germinacion else '',
                dias_reales,
                g.prediccion_dias_estimados or '',
                float(g.prediccion_confianza) if g.prediccion_confianza else '',
                g.prediccion_tipo or '',
            ])

        return response

    except Exception as e:
        logger.error(f"Error exportando datos de reentrenamiento: {e}")
        return Response({'error': str(e)}, status=500)


# =============================================================================
# REENTRENAMIENTO DE MODELOS ML
# =============================================================================

@api_view(['POST'])
@permission_classes([IsAdministrator])
@throttle_classes([ReentrenamientoThrottle])
def reentrenar_modelos(request):
    """
    Reentrena los modelos ML (ASÍNCRONO).
    Solo admins. Rate limited: máximo 1 por hora.
    """
    from django.core.cache import cache
    from ..tasks import reentrenar_modelos_task
    from ..validators import InputValidator
    from django.core.exceptions import ValidationError as DjangoValidationError

    try:
        # Validar modelo
        modelo = request.data.get('modelo', 'ambos')
        modelos_validos = ['polinizacion', 'germinacion', 'ambos']

        try:
            modelo = InputValidator.validate_choice(modelo, 'modelo', modelos_validos)
        except DjangoValidationError as e:
            logger.warning(f"Invalid modelo: {modelo}")
            return Response({'error': str(e)}, status=400)

        # Verificar si hay reentrenamiento activo globalmente
        lock_key = 'reentrenamiento_activo'
        if cache.get(lock_key):
            logger.warning(f"Reentrenamiento bloqueado: uno ya activo, usuario: {request.user.username}")
            response = Response(
                {
                    'error': 'Ya hay un reentrenamiento en progreso. Por favor intenta más tarde.',
                },
                status=429
            )
            response['Retry-After'] = '300'  # 5 minutos
            return response

        # Establecer lock inicial (60s) - la tarea lo renovará periódicamente
        cache.set(lock_key, True, 60)

        # Enviar task asíncrona
        task = reentrenar_modelos_task.delay(modelo, request.user.id)

        logger.info(f"Reentrenamiento iniciado: user={request.user.username}, modelo={modelo}, task_id={task.id}")

        return Response(
            {
                'success': True,
                'message': 'Reentrenamiento iniciado',
                'task_id': task.id,
                'modelo': modelo,
                'status_url': f'/api/predicciones/reentrenamiento-status/{task.id}/'
            },
            status=202
        )

    except Exception as e:
        logger.exception(f"Error iniciando reentrenamiento para user={request.user.id}")
        cache.delete('reentrenamiento_activo')
        return Response(
            {'error': 'Error iniciando reentrenamiento. Intenta de nuevo más tarde.'},
            status=500
        )


@api_view(['GET'])
@permission_classes([IsAdministrator])
def reentrenamiento_status(request, task_id):
    """
    Obtiene el estado de un reentrenamiento asíncrono.
    NO expone detalles internos de errores.
    """
    from ..tasks import reentrenar_modelos_task
    from django.core.cache import cache

    try:
        # Validar task_id es UUID válido
        if not isinstance(task_id, str) or len(task_id) < 10:
            return Response(
                {'error': 'ID de tarea inválido'},
                status=400
            )

        task_result = reentrenar_modelos_task.AsyncResult(task_id)

        response_data = {
            'task_id': task_id,
            'status': task_result.status,
        }

        if task_result.status == 'PENDING':
            response_data['message'] = 'La tarea está en la cola'
            response_data['progress'] = 0

        elif task_result.status == 'STARTED':
            response_data['message'] = 'Reentrenamiento en progreso'
            response_data['progress'] = 50

        elif task_result.status == 'SUCCESS':
            response_data['message'] = 'Reentrenamiento completado exitosamente'
            response_data['result'] = task_result.result
            response_data['progress'] = 100
            cache.delete('reentrenamiento_activo')

        elif task_result.status == 'FAILURE':
            # NO exponer detalles del error interno
            response_data['message'] = 'Error en el reentrenamiento'
            response_data['error'] = 'No se pudo completar el reentrenamiento. Contacta a soporte si el problema persiste.'
            response_data['progress'] = 0
            # Log el error interno para debugging
            logger.error(f"Task {task_id} failed: {type(task_result.info).__name__}: {str(task_result.info)}")
            cache.delete('reentrenamiento_activo')

        elif task_result.status == 'RETRY':
            response_data['message'] = 'Reintentando después de un error'
            response_data['progress'] = 25

        return Response(response_data)

    except Exception as e:
        # Log error completo internamente
        logger.exception(f"Error obteniendo estado del reentrenamiento: {task_id}")
        # Respuesta genérica al cliente
        return Response(
            {'error': 'No se pudo obtener el estado del reentrenamiento. Intenta de nuevo más tarde.'},
            status=500
        )


@api_view(['GET'])
@permission_classes([IsAdministrator])
@throttle_classes([ConteosReentrenamientoThrottle])
def conteos_reentrenamiento(request):
    """
    Retorna el conteo de registros FINALIZADOS disponibles para reentrenamiento.
    Solo admins.
    """
    from ..services.reentrenamiento_service import ReentrenamientoService
    service = ReentrenamientoService()
    return Response({
        'polinizacion': service.contar_datos_polinizacion(),
        'germinacion': service.contar_datos_germinacion(),
        'minimo_requerido': ReentrenamientoService.MIN_REGISTROS,
    }, status=200)