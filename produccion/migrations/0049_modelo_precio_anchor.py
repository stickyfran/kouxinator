# Generated manually — adds costo_al_ajustar and ultimo_ajuste_precio_en to Modelo
# for detecting when price has become stale relative to updated costs.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0048_correo_argentino_config'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicalmodelo',
            name='costo_al_ajustar',
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=14,
                null=True, verbose_name='Costo total al último ajuste de precio',
                help_text='Snapshot de costo_total cuando se ajustó precio_lista por última vez',
            ),
        ),
        migrations.AddField(
            model_name='historicalmodelo',
            name='ultimo_ajuste_precio_en',
            field=models.DateTimeField(
                blank=True, null=True,
                verbose_name='Último ajuste de precio',
                help_text='Cuándo se modificó precio_lista por última vez',
            ),
        ),
        migrations.AddField(
            model_name='modelo',
            name='costo_al_ajustar',
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=14,
                null=True, verbose_name='Costo total al último ajuste de precio',
                help_text='Snapshot de costo_total cuando se ajustó precio_lista por última vez',
            ),
        ),
        migrations.AddField(
            model_name='modelo',
            name='ultimo_ajuste_precio_en',
            field=models.DateTimeField(
                blank=True, null=True,
                verbose_name='Último ajuste de precio',
                help_text='Cuándo se modificó precio_lista por última vez',
            ),
        ),
    ]
