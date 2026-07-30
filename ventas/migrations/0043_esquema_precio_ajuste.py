# Adds ajuste field to EsquemaPrecioCanal + backfills from existing porcentaje

from django.db import migrations, models
from decimal import Decimal


def backfill_ajuste(apps, schema_editor):
    """Set ajuste = porcentaje - margen_objetivo for existing records.
    Uses default margen_objetivo (45%) since ConfiguracionSistema may not exist yet.
    """
    EsquemaPrecioCanal = apps.get_model('ventas', 'EsquemaPrecioCanal')
    default_margen = Decimal('45.00')
    for esq in EsquemaPrecioCanal.objects.all():
        esq.ajuste = esq.porcentaje - default_margen
        esq.save(update_fields=['ajuste'])


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0042_add_tipo_item_detallepedido'),
    ]

    operations = [
        migrations.AddField(
            model_name='esquemapreciocanal',
            name='ajuste',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=6,
                verbose_name='Ajuste respecto al margen objetivo',
                help_text='Diferencia respecto a ConfiguracionSistema.margen_objetivo. '
                          'Ej: si margen_objetivo=45 y ajuste=-10 → efectivo=35%',
            ),
        ),
        migrations.AlterField(
            model_name='esquemapreciocanal',
            name='porcentaje',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=6,
                verbose_name='% de aumento (efectivo)',
                help_text='Porcentaje efectivo aplicado al precio. 0 = precio lista, 20 = +20%',
            ),
        ),
        migrations.RunPython(backfill_ajuste, migrations.RunPython.noop),
    ]
