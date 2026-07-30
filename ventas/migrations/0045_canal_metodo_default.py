# Adds metodo_pago_default FK to CanalVenta

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0044_merge_efectivo_transferencia'),
    ]

    operations = [
        migrations.AddField(
            model_name='canalventa',
            name='metodo_pago_default',
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='canales_default',
                to='ventas.metodopago',
                verbose_name='Método de pago por defecto',
                help_text='Método de pago que se preselecciona al hacer una venta rápida en este canal',
            ),
        ),
        migrations.AddField(
            model_name='historicalcanalventa',
            name='metodo_pago_default',
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='+',
                to='ventas.metodopago',
                verbose_name='Método de pago por defecto',
                help_text='Método de pago que se preselecciona al hacer una venta rápida en este canal',
            ),
        ),
    ]
