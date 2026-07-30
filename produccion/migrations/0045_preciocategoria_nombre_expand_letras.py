# Generated manually: expand PrecioCategoria.letra max_length 1→10, add nombre,
# expand Modelo.categoria_precio max_length 1→10, remove hardcoded choices.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0044_configuracionintegraciones'),
    ]

    operations = [
        # ── PrecioCategoria ───────────────────────────────────────────
        migrations.AlterField(
            model_name='preciocategoria',
            name='letra',
            field=models.CharField(
                help_text='Código corto único (ej. A, B, CP, H). Se usa como identificador interno.',
                max_length=10, unique=True, verbose_name='Código',
            ),
        ),
        migrations.AddField(
            model_name='preciocategoria',
            name='nombre',
            field=models.CharField(
                blank=True, default='',
                help_text="Nombre descriptivo para mostrar (ej. 'Camperas masculinas'). Opcional.",
                max_length=100, verbose_name='Nombre',
            ),
        ),
        # ── Modelo ────────────────────────────────────────────────────
        migrations.AlterField(
            model_name='modelo',
            name='categoria_precio',
            field=models.CharField(
                blank=True,
                help_text='Código de categoría (A, B, CP, etc.). Se sincroniza automáticamente desde Precios por Categoría.',
                max_length=10, null=True, verbose_name='Categoría de precio',
            ),
        ),
        migrations.AlterField(
            model_name='historicalmodelo',
            name='categoria_precio',
            field=models.CharField(
                blank=True, max_length=10, null=True, verbose_name='Categoría de precio',
            ),
        ),
    ]
