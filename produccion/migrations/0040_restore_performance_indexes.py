"""Restore and add composite performance indexes for UnidadFisica and Taller.

Migration 0014 originally created these indexes, but 0015 removed them.
This migration re-creates the essential ones plus additional covering indexes
for the taller_list and taller_detail views.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("produccion", "0039_remito_automatico"),
    ]

    operations = [
        # ── UnidadFisica: covering index for taller_list main query ──
        # WHERE is_deleted=False AND estado_produccion IN (...) ORDER BY fecha_creacion
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["is_deleted", "estado_produccion", "fecha_creacion"],
                name="idx_unidad_del_estado_fecha",
            ),
        ),
        # ── UnidadFisica: taller_detail – filter by taller_corte + estado ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["taller_corte", "estado_produccion"],
                name="idx_unidad_corte_estado",
            ),
        ),
        # ── UnidadFisica: taller_detail – filter by taller_confeccion + estado ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["taller_confeccion", "estado_produccion"],
                name="idx_unidad_conf_estado",
            ),
        ),
        # ── UnidadFisica: taller_detail – filter by taller_corte + pagado_corte ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["taller_corte", "pagado_corte"],
                name="idx_unidad_corte_pagado",
            ),
        ),
        # ── UnidadFisica: taller_detail – filter by taller_confeccion + pagado_confeccion ──
        migrations.AddIndex(
            model_name="unidadfisica",
            index=models.Index(
                fields=["taller_confeccion", "pagado_confeccion"],
                name="idx_unidad_conf_pagado",
            ),
        ),
        # ── Taller: filter by tipo + is_deleted for talleres_corte / talleres_confeccion ──
        migrations.AddIndex(
            model_name="taller",
            index=models.Index(
                fields=["tipo", "is_deleted"],
                name="idx_taller_tipo_del",
            ),
        ),
    ]
