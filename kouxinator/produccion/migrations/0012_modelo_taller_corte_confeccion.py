import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0011_configuracion_sistema'),
    ]

    operations = [
        migrations.AddField(
            model_name='modelo',
            name='taller_corte',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='modelos_corte',
                to='produccion.taller',
                verbose_name='Taller de corte',
            ),
        ),
        migrations.AddField(
            model_name='modelo',
            name='costo_corte',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Dejar vacío para usar el precio estándar del taller',
                max_digits=10,
                null=True,
                verbose_name='Costo de corte por prenda',
            ),
        ),
        migrations.AddField(
            model_name='modelo',
            name='taller_confeccion',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='modelos_confeccion',
                to='produccion.taller',
                verbose_name='Taller de confección',
            ),
        ),
        migrations.AddField(
            model_name='modelo',
            name='costo_confeccion',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Dejar vacío para usar el precio estándar del taller',
                max_digits=10,
                null=True,
                verbose_name='Costo de confección por prenda',
            ),
        ),
        migrations.AddField(
            model_name='historicalmodelo',
            name='taller_corte',
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name='+',
                to='produccion.taller',
                verbose_name='Taller de corte',
            ),
        ),
        migrations.AddField(
            model_name='historicalmodelo',
            name='costo_corte',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Dejar vacío para usar el precio estándar del taller',
                max_digits=10,
                null=True,
                verbose_name='Costo de corte por prenda',
            ),
        ),
        migrations.AddField(
            model_name='historicalmodelo',
            name='taller_confeccion',
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name='+',
                to='produccion.taller',
                verbose_name='Taller de confección',
            ),
        ),
        migrations.AddField(
            model_name='historicalmodelo',
            name='costo_confeccion',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Dejar vacío para usar el precio estándar del taller',
                max_digits=10,
                null=True,
                verbose_name='Costo de confección por prenda',
            ),
        ),
    ]
