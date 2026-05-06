from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone


@dataclass
class Costs:
    corte: Decimal
    confeccion: Decimal


def _parse_date(s: str) -> datetime:
    # Accept YYYY-MM-DD
    return datetime.strptime(s, "%Y-%m-%d")


def _cost_from_taller(taller, *, kind: str) -> Decimal:
    if not taller:
        return Decimal("0")
    if kind == "corte":
        return getattr(taller, "precio_estandar_corte", None) or Decimal("0")
    return getattr(taller, "precio_estandar_confeccion", None) or Decimal("0")


def _resolve_costs(unidad) -> Costs:
    # Prefer explicit unit talleres; fallback to modelo talleres.
    modelo = getattr(unidad, "modelo", None)

    t_corte = getattr(unidad, "taller_corte", None) or (getattr(modelo, "taller_corte", None) if modelo else None)
    t_conf = getattr(unidad, "taller_confeccion", None) or (getattr(modelo, "taller_confeccion", None) if modelo else None)

    return Costs(
        corte=_cost_from_taller(t_corte, kind="corte"),
        confeccion=_cost_from_taller(t_conf, kind="confeccion"),
    )


class Command(BaseCommand):
    help = (
        "Backfill de costos de taller en UnidadFisica para meses iniciales.\n"
        "\n"
        "Propaga los costos 'actuales' (precios estándar de talleres) a unidades históricas,\n"
        "para que los reportes antiguos (Feb/Mar) queden coherentes.\n"
        "\n"
        "Por defecto SOLO actualiza costos en 0. Usá --force para sobrescribir.\n"
        "Modo por defecto: dry-run. Usá --apply para escribir.\n"
    )

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="date_from", required=True, help="Fecha inicio (YYYY-MM-DD).")
        parser.add_argument("--to", dest="date_to", required=True, help="Fecha fin (YYYY-MM-DD).")
        parser.add_argument("--apply", action="store_true", help="Aplica cambios (por defecto dry-run).")
        parser.add_argument("--force", action="store_true", help="Sobrescribe costos aunque no sean 0.")
        parser.add_argument(
            "--include-deleted",
            action="store_true",
            help="Incluye unidades soft-deleted (por defecto se excluyen).",
        )
        parser.add_argument(
            "--only-estados",
            default="",
            help="Filtra por estados (comma). Ej: STOCK,VENDIDO,CONFECCION",
        )
        parser.add_argument("--limit", type=int, default=25, help="Máximo de IDs a listar por reporte.")

    def handle(self, *args, **options):
        from produccion.models import UnidadFisica

        date_from = _parse_date(options["date_from"])
        date_to = _parse_date(options["date_to"])
        # Interpret as local timezone datetimes (inclusive bounds)
        dt_from = timezone.make_aware(datetime(date_from.year, date_from.month, date_from.day, 0, 0, 0))
        dt_to = timezone.make_aware(datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59))

        apply = bool(options.get("apply"))
        force = bool(options.get("force"))
        include_deleted = bool(options.get("include_deleted"))
        limit = int(options.get("limit") or 25)

        estados_raw = (options.get("only_estados") or "").strip()
        estados = [e.strip() for e in estados_raw.split(",") if e.strip()]

        qs = UnidadFisica.all_objects if include_deleted else UnidadFisica.objects
        qs = qs.filter(fecha_creacion__gte=dt_from, fecha_creacion__lte=dt_to)
        if estados:
            qs = qs.filter(estado_produccion__in=estados)

        # Only units that have at least a model or talleres to derive costs
        qs = qs.select_related("modelo", "taller_corte", "taller_confeccion", "modelo__taller_corte", "modelo__taller_confeccion")

        if not force:
            qs = qs.filter(Q(costo_corte_real=0) | Q(costo_confeccion_real=0))

        total = qs.count()
        self.stdout.write(f"Rango: {dt_from:%Y-%m-%d} → {dt_to:%Y-%m-%d}")
        self.stdout.write(f"Unidades candidatas: {total} (force={force}, include_deleted={include_deleted})")

        sample_ids = list(qs.order_by("pk").values_list("pk", flat=True)[:limit])
        if sample_ids:
            self.stdout.write(f"Ejemplos ids: {', '.join(str(i) for i in sample_ids)}")

        if not apply:
            self.stdout.write(self.style.WARNING("Dry-run. Usá --apply para aplicar cambios."))
            return

        updated = 0
        with transaction.atomic():
            for u in qs.select_for_update().iterator(chunk_size=500):
                costs = _resolve_costs(u)
                fields = []

                if force or (u.costo_corte_real == 0):
                    if costs.corte and u.costo_corte_real != costs.corte:
                        u.costo_corte_real = costs.corte
                        fields.append("costo_corte_real")
                if force or (u.costo_confeccion_real == 0):
                    if costs.confeccion and u.costo_confeccion_real != costs.confeccion:
                        u.costo_confeccion_real = costs.confeccion
                        fields.append("costo_confeccion_real")

                if fields:
                    u.save(update_fields=fields)
                    updated += 1

        self.stdout.write(self.style.SUCCESS(f"Unidades actualizadas: {updated}"))

