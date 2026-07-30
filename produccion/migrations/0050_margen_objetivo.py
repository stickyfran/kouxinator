# Generated manually — adds margen_objetivo to ConfiguracionSistema

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0049_modelo_precio_anchor'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracionsistema',
            name='margen_objetivo',
            field=models.DecimalField(
                decimal_places=2, default=45.0, max_digits=5,
                verbose_name='Margen objetivo (%)',
                help_text='Porcentaje de margen de ganancia deseado sobre el precio de venta final (Gross Margin). '
                          'Usado para calcular precio sugerido = costo / (1 - margen/100)',
            ),
        ),
    ]
