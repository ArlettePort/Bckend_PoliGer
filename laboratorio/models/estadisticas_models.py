"""
Modelos para almacenar histórico de estadísticas
"""
from django.db import models
from django.utils import timezone
import json


class EstadisticasModeloSnapshot(models.Model):
    """
    Snapshot diario de estadísticas de modelos ML
    Se guarda automáticamente cada día para historiales
    """
    MODELOS = [
        ('polinizacion', 'XGBoost Polinización'),
        ('germinacion', 'Random Forest Germinación'),
    ]

    modelo = models.CharField(max_length=20, choices=MODELOS)
    fecha = models.DateField(default=timezone.now, db_index=True)

    # Métricas del modelo
    r2 = models.FloatField(null=True)
    rmse = models.FloatField(null=True)
    mae = models.FloatField(null=True)

    # Telemetría
    total_predicciones = models.PositiveIntegerField(default=0)
    cache_hits = models.PositiveIntegerField(default=0)
    confianza_promedio = models.FloatField(default=0.0)
    confianza_min = models.FloatField(default=100.0)
    confianza_max = models.FloatField(default=0.0)

    # Metadatos
    version = models.CharField(max_length=50, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'estadisticas_modelo_snapshot'
        indexes = [
            models.Index(fields=['modelo', 'fecha']),
            models.Index(fields=['fecha']),
        ]
        unique_together = [['modelo', 'fecha']]

    def __str__(self):
        return f"{self.get_modelo_display()} - {self.fecha}"


class AlertaEstadisticas(models.Model):
    """
    Alertas generadas por caída de métricas
    """
    TIPOS_ALERTA = [
        ('confianza_baja', 'Confianza Baja (<70%)'),
        ('modelo_inactivo', 'Modelo Inactivo'),
        ('sin_predicciones', 'Sin Predicciones'),
        ('metricas_degradadas', 'Métricas Degradadas'),
    ]

    ESTADOS = [
        ('activa', 'Activa'),
        ('resuelta', 'Resuelta'),
        ('ignorada', 'Ignorada'),
    ]

    modelo = models.CharField(max_length=20, choices=EstadisticasModeloSnapshot.MODELOS)
    tipo_alerta = models.CharField(max_length=30, choices=TIPOS_ALERTA)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='activa')

    descripcion = models.TextField()
    valor_actual = models.FloatField(null=True)
    valor_umbral = models.FloatField(null=True)

    # Timestamps
    fecha_inicio = models.DateTimeField(auto_now_add=True, db_index=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'alertas_estadisticas'
        indexes = [
            models.Index(fields=['modelo', 'estado', 'fecha_inicio']),
            models.Index(fields=['estado', 'fecha_inicio']),
        ]

    def __str__(self):
        return f"{self.get_tipo_alerta_display()} - {self.modelo}"

    def marcar_resuelta(self):
        """Marca la alerta como resuelta"""
        self.estado = 'resuelta'
        self.fecha_resolucion = timezone.now()
        self.save()
