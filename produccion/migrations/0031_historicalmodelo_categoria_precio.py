# Generated manually: add categoria_precio to history table

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0030_precios_categoria'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicalmodelo',
            name='categoria_precio',
            field=models.CharField(
                blank=True,
                null=True,
                choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D'), ('E', 'E'), ('F', 'F')],
                max_length=1,
                verbose_name='Categoría de precio',
            ),
        ),
    ]

