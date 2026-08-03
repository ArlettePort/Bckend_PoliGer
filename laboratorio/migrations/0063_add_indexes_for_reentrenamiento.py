# Generated migration for optimizing reentrenamiento queries

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('laboratorio', '0062_passwordresettoken'),
    ]

    operations = [
        # Índices para Polinización
        migrations.AddIndex(
            model_name='polinizacion',
            index=models.Index(fields=['estado_polinizacion'], name='idx_polinizacion_estado'),
        ),
        migrations.AddIndex(
            model_name='polinizacion',
            index=models.Index(fields=['archivo_origen'], name='idx_polinizacion_archivo'),
        ),
        migrations.AddIndex(
            model_name='polinizacion',
            index=models.Index(
                fields=['estado_polinizacion', 'fechapol', 'archivo_origen'],
                name='idx_polinizacion_composite'
            ),
        ),
        # Índices para Germinación
        migrations.AddIndex(
            model_name='germinacion',
            index=models.Index(fields=['estado_germinacion'], name='idx_germinacion_estado'),
        ),
        migrations.AddIndex(
            model_name='germinacion',
            index=models.Index(fields=['archivo_origen'], name='idx_germinacion_archivo'),
        ),
        migrations.AddIndex(
            model_name='germinacion',
            index=models.Index(
                fields=['estado_germinacion', 'fecha_siembra', 'archivo_origen'],
                name='idx_germinacion_composite'
            ),
        ),
    ]
