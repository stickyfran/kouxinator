"""Add indexes for frequently filtered/ordered fields on UnidadFisica and Taller."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("produccion", "0013_configuraciongsheets"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["estado_produccion"],
                name="idx_unidad_estado",
            ),
        ),
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["estado_produccion", "taller_corte"],
                name="idx_unidad_estado_corte",
            ),
        ),
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["estado_produccion", "taller_confeccion"],
                name="idx_unidad_estado_confeccion",
            ),
        ),
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["estado_produccion", "is_deleted"],
                name="idx_unidad_estado_deleted",
            ),
        ),
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["pagado_corte"],
                name="idx_unidad_pagado_corte",
            ),
        ),
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["pagado_confeccion"],
                name="idx_unidad_pagado_conf",
            ),
        ),
        migrations.AddIndex(
            model_name="taller",
            index=models.Index(
                fields=["tipo"],
                name="idx_taller_tipo",
            ),
        ),
    ]
