"""Add indexes on date fields used by the reports dashboard.

The /reportes/ view heavily filters UnidadFisica by fecha_stock, fecha_corte,
fecha_confeccion, and fecha_vendido in range queries. Without indexes these
cause full table scans on every request.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("produccion", "0040_restore_performance_indexes"),
    ]

    operations = [
        # ── Range filter on stock query: fecha_stock__isnull=False, fecha_stock__lt=end ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["fecha_stock"],
                name="idx_unidad_fecha_stock",
            ),
        ),
        # ── Range filter: fecha_corte__gte=start, fecha_corte__lt=end ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["fecha_corte"],
                name="idx_unidad_fecha_corte",
            ),
        ),
        # ── Range filter: fecha_confeccion__gte=start, fecha_confeccion__lt=end ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["fecha_confeccion"],
                name="idx_unidad_fecha_conf",
            ),
        ),
        # ── Range filter: fecha_vendido__gte=start OR fecha_vendido__isnull ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["fecha_vendido"],
                name="idx_unidad_fecha_vendido",
            ),
        ),
    ]
