from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0032_remito_taller'),
    ]

    operations = [
        migrations.AddField(
            model_name='pagotaller',
            name='remito_taller',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='pagos_del_remito',
                to='produccion.remitotaller',
                verbose_name='Remito asociado',
            ),
        ),
    ]
