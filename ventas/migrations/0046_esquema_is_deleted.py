from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0045_canal_metodo_default'),
    ]

    operations = [
        migrations.AddField(
            model_name='esquemapreciocanal',
            name='is_deleted',
            field=models.BooleanField(
                default=False,
                verbose_name='Anulado',
                help_text='Indica si este esquema fue anulado para este canal de venta',
            ),
        ),
    ]
