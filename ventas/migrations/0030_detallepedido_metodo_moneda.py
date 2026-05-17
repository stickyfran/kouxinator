# Generated manually

from django.db import migrations, models
import django.db.models.deletion


def copiar_pago_pedido_a_detalles(apps, schema_editor):
    DetallePedido = apps.get_model('ventas', 'DetallePedido')
    Pedido = apps.get_model('ventas', 'Pedido')
    for d in DetallePedido.objects.all().iterator(chunk_size=500):
        try:
            p = Pedido.objects.get(pk=d.pedido_id)
        except Pedido.DoesNotExist:
            continue
        d.metodo_pago_id = p.metodo_pago_id
        d.moneda_pago = p.moneda_pago or 'ARS'
        d.save(update_fields=['metodo_pago_id', 'moneda_pago'])


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0029_movimientoenvio_correo_consultado_en_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='detallepedido',
            name='metodo_pago',
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                to='ventas.metodopago',
                verbose_name='Método de pago',
            ),
        ),
        migrations.AddField(
            model_name='detallepedido',
            name='moneda_pago',
            field=models.CharField(
                blank=True,
                choices=[('ARS', 'Pesos (ARS)'), ('USD', 'Dólares (USD)')],
                default='ARS',
                max_length=3,
                verbose_name='Moneda del ítem',
            ),
        ),
        migrations.AddField(
            model_name='historicaldetallepedido',
            name='metodo_pago',
            field=models.ForeignKey(
                blank=True, db_constraint=False, null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name='+',
                to='ventas.metodopago',
                verbose_name='Método de pago',
            ),
        ),
        migrations.AddField(
            model_name='historicaldetallepedido',
            name='moneda_pago',
            field=models.CharField(
                blank=True,
                choices=[('ARS', 'Pesos (ARS)'), ('USD', 'Dólares (USD)')],
                default='ARS',
                max_length=3,
                verbose_name='Moneda del ítem',
            ),
        ),
        migrations.RunPython(copiar_pago_pedido_a_detalles, migrations.RunPython.noop),
    ]
