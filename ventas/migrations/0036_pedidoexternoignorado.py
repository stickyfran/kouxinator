# Generated migration for PedidoExternoIgnorado model

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('ventas', '0035_increase_remito_precio_digits'),
    ]

    operations = [
        migrations.CreateModel(
            name='PedidoExternoIgnorado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source', models.CharField(choices=[('woocommerce', 'WooCommerce'), ('mercadolibre', 'Mercado Libre')], max_length=20, verbose_name='Origen')),
                ('external_id', models.CharField(db_index=True, max_length=64, verbose_name='ID externo')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Pedido externo ignorado',
                'verbose_name_plural': 'Pedidos externos ignorados',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='pedidoexternoignorado',
            constraint=models.UniqueConstraint(fields=['source', 'external_id'], name='uniq_pedido_externo_ignorado_source_id'),
        ),
    ]
