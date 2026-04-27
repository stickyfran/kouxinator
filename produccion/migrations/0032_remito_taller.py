from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0031_historicalmodelo_categoria_precio'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='RemitoTaller',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha', models.DateTimeField(auto_now_add=True, verbose_name='Fecha')),
                ('tipo', models.CharField(choices=[('CONFECCION', 'Confección'), ('CORTE', 'Corte')], default='CONFECCION', max_length=20, verbose_name='Tipo')),
                ('notas', models.TextField(blank=True, default='', verbose_name='Notas')),
                ('registrado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL, verbose_name='Registrado por')),
                ('taller', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='remitos', to='produccion.taller', verbose_name='Taller')),
            ],
            options={
                'verbose_name': 'Remito de Taller',
                'verbose_name_plural': 'Remitos de Taller',
                'ordering': ['-fecha', '-pk'],
            },
        ),
        migrations.AddField(
            model_name='remitotaller',
            name='unidades',
            field=models.ManyToManyField(blank=True, related_name='remitos_taller', to='produccion.unidadfisica', verbose_name='Unidades incluidas'),
        ),
    ]

