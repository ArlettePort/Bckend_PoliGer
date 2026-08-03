# Generated migration for estadísticas models

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('laboratorio', '0063_add_indexes_for_reentrenamiento'),
    ]

    operations = [
        migrations.CreateModel(
            name='EstadisticasModeloSnapshot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('modelo', models.CharField(choices=[('polinizacion', 'XGBoost Polinización'), ('germinacion', 'Random Forest Germinación')], max_length=20)),
                ('fecha', models.DateField(db_index=True, default='2026-08-02')),
                ('r2', models.FloatField(null=True)),
                ('rmse', models.FloatField(null=True)),
                ('mae', models.FloatField(null=True)),
                ('total_predicciones', models.PositiveIntegerField(default=0)),
                ('cache_hits', models.PositiveIntegerField(default=0)),
                ('confianza_promedio', models.FloatField(default=0.0)),
                ('confianza_min', models.FloatField(default=100.0)),
                ('confianza_max', models.FloatField(default=0.0)),
                ('version', models.CharField(blank=True, max_length=50)),
                ('timestamp', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'estadisticas_modelo_snapshot',
            },
        ),
        migrations.CreateModel(
            name='AlertaEstadisticas',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('modelo', models.CharField(choices=[('polinizacion', 'XGBoost Polinización'), ('germinacion', 'Random Forest Germinación')], max_length=20)),
                ('tipo_alerta', models.CharField(choices=[('confianza_baja', 'Confianza Baja (<70%)'), ('modelo_inactivo', 'Modelo Inactivo'), ('sin_predicciones', 'Sin Predicciones'), ('metricas_degradadas', 'Métricas Degradadas')], max_length=30)),
                ('estado', models.CharField(choices=[('activa', 'Activa'), ('resuelta', 'Resuelta'), ('ignorada', 'Ignorada')], default='activa', max_length=20)),
                ('descripcion', models.TextField()),
                ('valor_actual', models.FloatField(null=True)),
                ('valor_umbral', models.FloatField(null=True)),
                ('fecha_inicio', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('fecha_resolucion', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'db_table': 'alertas_estadisticas',
            },
        ),
        migrations.AddIndex(
            model_name='estadisticas_modelo_snapshot',
            index=models.Index(fields=['modelo', 'fecha'], name='idx_estadi_modelo_fecha'),
        ),
        migrations.AddIndex(
            model_name='estadisticas_modelo_snapshot',
            index=models.Index(fields=['fecha'], name='idx_estadisticas_fecha'),
        ),
        migrations.AddIndex(
            model_name='alertaestadisticas',
            index=models.Index(fields=['modelo', 'estado', 'fecha_inicio'], name='idx_alerta_modelo_estado'),
        ),
        migrations.AddIndex(
            model_name='alertaestadisticas',
            index=models.Index(fields=['estado', 'fecha_inicio'], name='idx_alerta_estado'),
        ),
    ]
