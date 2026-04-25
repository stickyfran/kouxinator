# Generated manually: imágenes de comprobantes en compras a proveedor

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0028_unidadfisica_notas_produccion'),
    ]

    operations = [
        migrations.CreateModel(
            name='ImagenComprobanteCompra',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('imagen', models.ImageField(upload_to='compras/comprobantes/%Y/%m/', verbose_name='Imagen del comprobante')),
                ('creado_en', models.DateTimeField(auto_now_add=True, verbose_name='Subida el')),
                ('compra', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='imagenes_comprobante', to='produccion.compraproveedor', verbose_name='Compra')),
            ],
            options={
                'verbose_name': 'Imagen de comprobante',
                'verbose_name_plural': 'Imágenes de comprobantes',
                'ordering': ['creado_en', 'pk'],
            },
        ),
    ]
