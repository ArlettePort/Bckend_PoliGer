"""
Vistas de utilidades y funciones auxiliares
"""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.http import JsonResponse, HttpResponse
from django.db.models import Avg, Count, Q, F, ExpressionWrapper, fields
from datetime import datetime, timedelta
import logging

from ..models import Germinacion, Polinizacion, Notification
from ..serializers import GerminacionSerializer, PolinizacionSerializer
from ..permissions import CanViewGerminaciones, CanViewPolinizaciones, CanViewReportes, CanGenerateReportes

logger = logging.getLogger(__name__)


# Funciones para generar reportes Excel
def apply_header_style(worksheet, row, columns):
    """Aplicar estilo de encabezado a una fila"""
    try:
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center")
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        for col in range(1, columns + 1):
            cell = worksheet.cell(row=row, column=col)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = border
    except ImportError:
        logger.warning("openpyxl no disponible para estilos de Excel")


def apply_data_style(worksheet, row, columns):
    """Aplicar estilo de datos a una fila"""
    try:
        from openpyxl.styles import Border, Side
        
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        for col in range(1, columns + 1):
            cell = worksheet.cell(row=row, column=col)
            cell.border = border
    except ImportError:
        logger.warning("openpyxl no disponible para estilos de Excel")


@api_view(['GET'])
@permission_classes([IsAuthenticated, CanViewGerminaciones])
def generar_reporte_germinaciones(request):
    """Generar reporte de germinaciones (Excel o PDF según parámetro formato)"""
    try:
        # Leer parámetros del request
        formato = request.GET.get('formato', 'excel').lower()

        # Construir filtros
        filtros = {
            'fecha_inicio': request.GET.get('fecha_inicio'),
            'fecha_fin': request.GET.get('fecha_fin'),
            'search': request.GET.get('search'),
        }

        # Limpiar filtros nulos
        filtros = {k: v for k, v in filtros.items() if v}

        logger.info(f"Generando reporte de germinaciones - formato: {formato}, filtros: {filtros}")

        # Usar ReportGenerator si está disponible
        try:
            from ..reports import ReportGenerator
            generator = ReportGenerator()

            if formato == 'pdf':
                resultado = generator.generate_pdf_report('germinaciones', filtros)
            else:
                resultado = generator.generate_excel_report('germinaciones', filtros)
        except ImportError:
            resultado = generar_reporte_basico_germinaciones(request)

        # Notificación de reporte generado
        try:
            from ..services.notification_service import notification_service
            tipo_fmt = 'PDF' if formato == 'pdf' else 'Excel'
            notification_service.crear_notificacion_sistema(
                usuario=request.user,
                tipo='ACTUALIZACION',
                titulo=f'Reporte de Germinaciones ({tipo_fmt})',
                mensaje=f'Se generó y descargó el reporte de germinaciones en formato {tipo_fmt}.',
                detalles={'accion': 'reporte', 'tipo': 'germinaciones', 'formato': formato}
            )
        except Exception as e:
            logger.warning(f"No se pudo crear notificacion de reporte germinaciones: {e}")
        return resultado
    except Exception as e:
        logger.error(f"Error generando reporte de germinaciones: {e}")
        return JsonResponse({"error": f"Error generando reporte: {str(e)}"}, status=500)


def generar_reporte_basico_germinaciones(request):
    """Generar reporte Excel básico de germinaciones"""
    try:
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter
        
        # Crear workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Germinaciones"
        
        # Encabezados
        headers = [
            'ID', 'Código', 'Género', 'Especie/Variedad', 'Fecha Siembra',
            'Cantidad Solicitada', 'No. Cápsulas', 'Estado Cápsulas',
            'Responsable', 'Fecha Creación'
        ]
        
        for col, header in enumerate(headers, 1):
            ws.cell(row=1, column=col, value=header)
        
        apply_header_style(ws, 1, len(headers))
        
        # Datos (iterator para no cargar todos los registros en memoria)
        germinaciones = Germinacion.objects.all().order_by('-fecha_creacion').iterator(chunk_size=500)

        for row, germ in enumerate(germinaciones, 2):
            ws.cell(row=row, column=1, value=germ.id)
            ws.cell(row=row, column=2, value=germ.codigo or '')
            ws.cell(row=row, column=3, value=germ.genero or '')
            ws.cell(row=row, column=4, value=germ.especie_variedad or '')
            ws.cell(row=row, column=5, value=germ.fecha_siembra.strftime('%Y-%m-%d') if germ.fecha_siembra else '')
            ws.cell(row=row, column=6, value=germ.cantidad_solicitada or 0)
            ws.cell(row=row, column=7, value=germ.no_capsulas or 0)
            ws.cell(row=row, column=8, value=germ.estado_capsula or '')
            ws.cell(row=row, column=9, value=germ.responsable or '')
            ws.cell(row=row, column=10, value=germ.fecha_creacion.strftime('%Y-%m-%d %H:%M') if germ.fecha_creacion else '')
            
            apply_data_style(ws, row, len(headers))
        
        # Ajustar ancho de columnas
        for col in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 15
        
        # Crear respuesta HTTP
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="germinaciones_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx"'
        
        wb.save(response)
        return response
        
    except Exception as e:
        logger.error(f"Error generando reporte básico de germinaciones: {e}")
        return JsonResponse({"error": f"Error generando reporte básico: {str(e)}"}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated, CanViewPolinizaciones])
def generar_reporte_polinizaciones(request):
    """Generar reporte de polinizaciones (Excel o PDF según parámetro formato)"""
    try:
        # Leer parámetros del request
        formato = request.GET.get('formato', 'excel').lower()

        # Construir filtros
        filtros = {
            'fecha_inicio': request.GET.get('fecha_inicio'),
            'fecha_fin': request.GET.get('fecha_fin'),
            'search': request.GET.get('search'),
        }

        # Limpiar filtros nulos
        filtros = {k: v for k, v in filtros.items() if v}

        logger.info(f"Generando reporte de polinizaciones - formato: {formato}, filtros: {filtros}")

        # Usar ReportGenerator si está disponible
        try:
            from ..reports import ReportGenerator
            generator = ReportGenerator()

            if formato == 'pdf':
                resultado = generator.generate_pdf_report('polinizaciones', filtros)
            else:
                resultado = generator.generate_excel_report('polinizaciones', filtros)
        except ImportError:
            resultado = generar_reporte_basico_polinizaciones(request)

        # Notificación de reporte generado
        try:
            from ..services.notification_service import notification_service
            tipo_fmt = 'PDF' if formato == 'pdf' else 'Excel'
            notification_service.crear_notificacion_sistema(
                usuario=request.user,
                tipo='ACTUALIZACION',
                titulo=f'Reporte de Polinizaciones ({tipo_fmt})',
                mensaje=f'Se generó y descargó el reporte de polinizaciones en formato {tipo_fmt}.',
                detalles={'accion': 'reporte', 'tipo': 'polinizaciones', 'formato': formato}
            )
        except Exception as e:
            logger.warning(f"No se pudo crear notificacion de reporte polinizaciones: {e}")
        return resultado
    except Exception as e:
        logger.error(f"Error generando reporte de polinizaciones: {e}")
        return JsonResponse({"error": f"Error generando reporte: {str(e)}"}, status=500)


def generar_reporte_basico_polinizaciones(request):
    """Generar reporte Excel básico de polinizaciones"""
    try:
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter
        
        # Crear workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Polinizaciones"
        
        # Encabezados
        headers = [
            'ID', 'Código', 'Género', 'Especie', 'Fecha Polinización',
            'Madre Género', 'Madre Especie', 'Padre Género', 'Padre Especie',
            'Nueva Género', 'Nueva Especie', 'Estado', 'Responsable', 'Fecha Creación'
        ]
        
        for col, header in enumerate(headers, 1):
            ws.cell(row=1, column=col, value=header)
        
        apply_header_style(ws, 1, len(headers))
        
        # Datos (iterator para no cargar todos los registros en memoria)
        polinizaciones = Polinizacion.objects.all().order_by('-fecha_creacion').iterator(chunk_size=500)

        for row, pol in enumerate(polinizaciones, 2):
            ws.cell(row=row, column=1, value=pol.numero)
            ws.cell(row=row, column=2, value=pol.codigo or '')
            ws.cell(row=row, column=3, value=pol.genero or '')
            ws.cell(row=row, column=4, value=pol.especie or '')
            ws.cell(row=row, column=5, value=pol.fechapol.strftime('%Y-%m-%d') if pol.fechapol else '')
            ws.cell(row=row, column=6, value=pol.madre_genero or '')
            ws.cell(row=row, column=7, value=pol.madre_especie or '')
            ws.cell(row=row, column=8, value=pol.padre_genero or '')
            ws.cell(row=row, column=9, value=pol.padre_especie or '')
            ws.cell(row=row, column=10, value=pol.nueva_genero or '')
            ws.cell(row=row, column=11, value=pol.nueva_especie or '')
            ws.cell(row=row, column=12, value=pol.estado or '')
            ws.cell(row=row, column=13, value=pol.responsable or '')
            ws.cell(row=row, column=14, value=pol.fecha_creacion.strftime('%Y-%m-%d %H:%M') if pol.fecha_creacion else '')
            
            apply_data_style(ws, row, len(headers))
        
        # Ajustar ancho de columnas
        for col in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 12
        
        # Crear respuesta HTTP
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="polinizaciones_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx"'
        
        wb.save(response)
        return response
        
    except Exception as e:
        logger.error(f"Error generando reporte básico de polinizaciones: {e}")
        return JsonResponse({"error": f"Error generando reporte básico: {str(e)}"}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated, CanViewGerminaciones])
def estadisticas_germinaciones(request):
    """Estadísticas de germinaciones (solo registros creados en el sistema)"""
    try:
        # Base queryset - excluir registros importados
        base_qs = Germinacion.objects.filter(
            Q(archivo_origen__isnull=True) | Q(archivo_origen='')
        )

        # Totales por estado
        estados_count = base_qs.values('estado_capsula').annotate(
            count=Count('id')
        ).order_by('estado_capsula')

        # Totales por mes (últimos 12 meses)
        from django.db.models.functions import TruncMonth
        fecha_limite = datetime.now() - timedelta(days=365)
        por_mes_raw = base_qs.filter(
            fecha_creacion__gte=fecha_limite
        ).annotate(
            mes=TruncMonth('fecha_creacion')
        ).values('mes').annotate(
            total=Count('id')
        ).order_by('mes')
        
        # Formatear datos por mes para el frontend
        por_mes = []
        for item in por_mes_raw:
            por_mes.append({
                'mes': item['mes'].strftime('%Y-%m-%d') if item['mes'] else '',
                'total': item['total']
            })
        
        # Promedio de cápsulas
        promedio_capsulas = base_qs.aggregate(
            promedio=Avg('no_capsulas')
        )['promedio'] or 0

        # Calcular tasa de éxito (germinaciones completadas vs total)
        # Una germinación es exitosa si tiene fecha de germinación o semilla en stock
        total_germinaciones = base_qs.count()
        germinaciones_exitosas = base_qs.filter(
            Q(fecha_germinacion__isnull=False) | Q(semilla_en_stock=True)
        ).count()
        tasa_exito = round((germinaciones_exitosas / total_germinaciones * 100), 2) if total_germinaciones > 0 else 0

        # Log para debugging
        logger.info(f"Total germinaciones: {total_germinaciones}, Exitosas: {germinaciones_exitosas}, Tasa: {tasa_exito}%")
        
        # Promedio real de días entre siembra y germinación (solo registros completados)
        resultado_dias = base_qs.filter(
            fecha_siembra__isnull=False,
            fecha_germinacion__isnull=False
        ).annotate(
            duracion=ExpressionWrapper(
                F('fecha_germinacion') - F('fecha_siembra'),
                output_field=fields.DurationField()
            )
        ).aggregate(promedio=Avg('duracion'))
        duracion_promedio = resultado_dias['promedio']
        promedio_dias_germinar = round(duracion_promedio.days, 1) if duracion_promedio else None
        
        # Top especies
        top_especies = base_qs.values('especie_variedad').annotate(
            count=Count('id')
        ).order_by('-count')[:10]
        
        return Response({
            'total': total_germinaciones,
            'tasa_exito': tasa_exito,
            'promedio_dias_germinar': promedio_dias_germinar,
            'promedio_capsulas': round(promedio_capsulas, 2),
            'estados': list(estados_count),
            'por_mes': por_mes,
            'top_especies': list(top_especies)
        })
        
    except Exception as e:
        logger.error(f"Error obteniendo estadísticas de germinaciones: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated, CanViewPolinizaciones])
def estadisticas_polinizaciones(request):
    """Estadísticas de polinizaciones"""
    try:
        # Obtener filtros de fecha si existen
        fecha_inicio = request.GET.get('fecha_inicio')
        fecha_fin = request.GET.get('fecha_fin')
        solo_nuevos = request.GET.get('solo_nuevos', 'false').lower() == 'true'

        # Base queryset - excluir registros importados por defecto
        base_qs = Polinizacion.objects.filter(
            Q(archivo_origen__isnull=True) | Q(archivo_origen='')
        )

        # Totales por estado
        estados_count = base_qs.values('estado').annotate(
            count=Count('numero')
        ).order_by('estado')
        
        # Totales por mes basado en fechapol (fecha de polinización) o fechamad (fecha de maduración) como respaldo
        from django.db.models.functions import TruncMonth, Coalesce
        from django.utils.dateparse import parse_date
        
        # Usar fechapol para la tendencia
        query = base_qs.filter(fechapol__isnull=False)

        # Aplicar filtros de fecha si existen
        if fecha_inicio:
            try:
                fecha_inicio_parsed = parse_date(fecha_inicio)
                if fecha_inicio_parsed:
                    query = query.filter(fechapol__gte=fecha_inicio_parsed)
            except Exception as e:
                logger.warning(f"Error parseando fecha_inicio: {e}")

        if fecha_fin:
            try:
                fecha_fin_parsed = parse_date(fecha_fin)
                if fecha_fin_parsed:
                    query = query.filter(fechapol__lte=fecha_fin_parsed)
            except Exception as e:
                logger.warning(f"Error parseando fecha_fin: {e}")

        # Si no hay filtros de fecha, usar los últimos 12 meses
        if not fecha_inicio and not fecha_fin:
            fecha_limite = datetime.now().date() - timedelta(days=365)
            query = query.filter(fechapol__gte=fecha_limite)

        # Log para debugging - contar antes de agrupar
        total_con_fecha = query.count()
        logger.info(f"Estadísticas polinizaciones - Total registros con fechapol: {total_con_fecha}")
        logger.info(f"Filtros aplicados - fecha_inicio: {fecha_inicio}, fecha_fin: {fecha_fin}")

        # Agrupar por mes usando fechapol
        por_mes_raw = query.annotate(
            mes=TruncMonth('fechapol')
        ).values('mes').annotate(
            total=Count('numero')
        ).order_by('mes')
        
        # Log para debugging
        logger.info(f"Estadísticas polinizaciones - Meses encontrados: {len(por_mes_raw)}")
        if por_mes_raw:
            logger.info(f"Estadísticas polinizaciones - Primeros meses: {list(por_mes_raw[:3])}")
        
        # Formatear datos por mes para el frontend
        por_mes = []
        for item in por_mes_raw:
            por_mes.append({
                'mes': item['mes'].strftime('%Y-%m-%d') if item['mes'] else '',
                'total': item['total']
            })
        
        # Calcular tasa de éxito (polinizaciones exitosas vs total)
        # Una polinización es exitosa si tiene fecha de maduración (fechamad) o cantidad disponible > 0
        total_polinizaciones = base_qs.count()
        polinizaciones_exitosas = base_qs.filter(
            Q(fechamad__isnull=False) | Q(cantidad_disponible__gt=0)
        ).count()
        polinizaciones_activas = total_polinizaciones - polinizaciones_exitosas
        tasa_exito = round((polinizaciones_exitosas / total_polinizaciones * 100), 2) if total_polinizaciones > 0 else 0

        # Log para debugging
        logger.info(f"Total polinizaciones: {total_polinizaciones}, Exitosas: {polinizaciones_exitosas}, Activas: {polinizaciones_activas}, Tasa: {tasa_exito}%")

        # Promedio real de semillas disponibles por polinización cosechada
        resultado_semillas = base_qs.filter(
            cantidad_disponible__gt=0
        ).aggregate(promedio=Avg('cantidad_disponible'))
        promedio_semillas_fruto = round(resultado_semillas['promedio'], 1) if resultado_semillas['promedio'] else None

        # Top géneros
        top_generos = base_qs.values('genero').annotate(
            count=Count('numero')
        ).order_by('-count')[:10]

        # Top especies
        top_especies = base_qs.values('especie').annotate(
            count=Count('numero')
        ).order_by('-count')[:10]

        return Response({
            'total': total_polinizaciones,
            'activas': polinizaciones_activas,
            'cosechas': polinizaciones_exitosas,
            'tasa_exito': tasa_exito,
            'promedio_semillas_fruto': promedio_semillas_fruto,
            'estados': list(estados_count),
            'por_mes': por_mes,
            'top_generos': list(top_generos),
            'top_especies': list(top_especies)
        })
        
    except Exception as e:
        logger.error(f"Error obteniendo estadísticas de polinizaciones: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def estadisticas_usuario(request):
    """Estadísticas específicas del usuario logueado - Solo registros creados por el usuario"""
    try:
        user = request.user

        # Estadísticas de germinaciones creadas por el usuario (excluyendo importadas)
        mis_germinaciones = Germinacion.objects.filter(
            creado_por=user
        ).filter(
            Q(archivo_origen__isnull=True) | Q(archivo_origen='')
        )
        total_germinaciones = mis_germinaciones.count()

        # Germinaciones actuales (en proceso, no finalizadas)
        germinaciones_actuales = mis_germinaciones.filter(
            estado_capsula__in=['Verde', 'En Proceso', 'Sin Fecha']
        ).exclude(
            estado_capsula__in=['Germinado', 'Finalizado']
        ).count()

        # Estadísticas de polinizaciones creadas por el usuario (excluyendo importadas)
        mis_polinizaciones = Polinizacion.objects.filter(
            creado_por=user
        ).filter(
            Q(archivo_origen__isnull=True) | Q(archivo_origen='')
        )
        total_polinizaciones = mis_polinizaciones.count()

        # Polinizaciones actuales (en proceso, no finalizadas)
        polinizaciones_actuales = mis_polinizaciones.filter(
            estado__in=['INGRESADO', 'EN_PROCESO', 'GERMINANDO']
        ).exclude(
            estado__in=['COMPLETADA', 'FINALIZADA']
        ).count()

        # Polinizaciones completadas (para cálculo de éxito promedio)
        polinizaciones_completadas = mis_polinizaciones.filter(
            estado__in=['COMPLETADA', 'FINALIZADA', 'MADURO', 'LISTO']
        ).count()

        # Germinaciones completadas (para cálculo de éxito promedio)
        germinaciones_completadas = mis_germinaciones.filter(
            estado_germinacion='FINALIZADO'
        ).count()

        # Notificaciones no leídas
        notificaciones_no_leidas = Notification.objects.filter(
            usuario=user,
            leida=False
        ).count()

        # Respuesta en el formato esperado por el frontend
        return Response({
            'total_polinizaciones': total_polinizaciones,
            'total_germinaciones': total_germinaciones,
            'polinizaciones_actuales': polinizaciones_actuales,
            'germinaciones_actuales': germinaciones_actuales,
            'polinizaciones_completadas': polinizaciones_completadas,
            'germinaciones_completadas': germinaciones_completadas,
            'usuario': user.username,
            'notificaciones_no_leidas': notificaciones_no_leidas
        })

    except Exception as e:
        logger.error(f"Error obteniendo estadísticas del usuario: {e}")
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated, CanGenerateReportes])
def generar_reporte_con_estadisticas(request):
    """Genera un reporte completo con estadísticas"""
    try:
        formato = request.GET.get('formato', 'excel').lower()
        incluir_estadisticas = request.GET.get('estadisticas', 'false').lower() == 'true'
        tipo_entidad = request.GET.get('tipo', 'ambos').lower()
        
        filtros = {
            'fecha_inicio': request.GET.get('fecha_inicio'),
            'fecha_fin': request.GET.get('fecha_fin'),
        }

        try:
            from ..reports import ReportGenerator
            generator = ReportGenerator()
            
            if incluir_estadisticas:
                if formato == 'pdf':
                    return generator.generate_pdf_report_with_stats(tipo_entidad, filtros)
                else:
                    return generator.generate_excel_report_with_stats(tipo_entidad, filtros)
            else:
                if formato == 'pdf':
                    return generator.generate_pdf_report(tipo_entidad, filtros)
                else:
                    return generator.generate_excel_report(tipo_entidad, filtros)

        except ImportError:
            logger.warning("ReportGenerator no disponible, usando reporte básico")
            if formato == 'pdf':
                return JsonResponse({
                    'error': 'Generación de PDF no disponible'
                }, status=500)
            else:
                return generar_reporte_basico_germinaciones(request)
                
    except Exception as e:
        logger.error(f"Error generando reporte con estadísticas: {e}")
        return Response({'error': str(e)}, status=500)