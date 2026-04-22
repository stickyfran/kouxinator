# Generated manually for notas de producción por unidad

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0027_add_insumo_imagen'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicalunidadfisica',
            name='notas_produccion',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Observaciones del artículo para taller (venta rápida / a producir).',
                verbose_name='Notas de producción',
            ),
        ),
        migrations.AddField(
            model_name='unidadfisica',
            name='notas_produccion',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Observaciones del artículo para taller (venta rápida / a producir).',
                verbose_name='Notas de producción',
            ),
        ),
    ]
