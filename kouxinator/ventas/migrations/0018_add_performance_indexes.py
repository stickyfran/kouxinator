"""Add indexes for frequently filtered fields on Pedido."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ventas", "0017_metodopago_remove_canalventa_porcentaje_aumento_and_more"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="pedido",
            index=models.Index(
                fields=["fecha_creacion"],
                name="idx_pedido_fecha",
            ),
        ),
        migrations.AddIndex(
            model_name="pedido",
            index=models.Index(
                fields=["estado_envio"],
                name="idx_pedido_estado_envio",
            ),
        ),
    ]
