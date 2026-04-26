# Generated manually: categorías de precio A–F

from django.db import migrations, models


def seed_categorias(apps, schema_editor):
    PrecioCategoria = apps.get_model('produccion', 'PrecioCategoria')
    for letra in ['A', 'B', 'C', 'D', 'E', 'F']:
        PrecioCategoria.objects.get_or_create(letra=letra, defaults={'precio': 0})


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0029_imagencomprobantecompra'),
    ]

    operations = [
        migrations.CreateModel(
            name='PrecioCategoria',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('letra', models.CharField(choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D'), ('E', 'E'), ('F', 'F')], max_length=1, unique=True)),
                ('precio', models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='Precio')),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Precio por Categoría',
                'verbose_name_plural': 'Precios por Categoría',
                'ordering': ['letra'],
            },
        ),
        migrations.AddField(
            model_name='modelo',
            name='categoria_precio',
            field=models.CharField(blank=True, choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D'), ('E', 'E'), ('F', 'F')], max_length=1, null=True, verbose_name='Categoría de precio'),
        ),
        migrations.RunPython(seed_categorias, migrations.RunPython.noop),
    ]

