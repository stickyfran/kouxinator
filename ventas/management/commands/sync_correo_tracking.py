"""
Management command: sync Correo Argentino tracking status.

Uso:
    python manage.py sync_correo_tracking [--all] [--dry-run] [--delay SECONDS]

Sincroniza el estado de los envíos de Correo Argentino para todos los
MovimientoEnvio que tienen número de seguimiento. Consulta la API de
Correo Argentino (web scraping) y actualiza los campos:

- correo_estado
- correo_eventos_json
- correo_consultado_en
- correo_error

Por defecto solo actualiza movimientos cuyo correo_consultado_en es NULL
o tiene más de `interval_minutes` minutos (configurable desde
ConfiguracionIntegraciones.correo_sync_interval_minutes).

Flags:
    --all          Ignorar el intervalo y refrescar todos los movimientos.
    --dry-run      Solo mostrar qué se actualizaría, sin consultar CA.
    --delay        Segundos de espera entre consultas (default: 2).

Compatibilidad con sistema operativo:
    Correo Argentino puede bloquear consultas rápidas. El delay por defecto
    de 2 segundos entre cada consulta es intencional.
"""
from __future__ import annotations

import logging
import time
from argparse import ArgumentParser
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from ventas.correo_argentino_service import consultar_estado
from ventas.models import MovimientoEnvio
from produccion.models import ConfiguracionIntegraciones

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Sincroniza estados de tracking de Correo Argentino."

    def add_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            "--all",
            action="store_true",
            dest="sync_all",
            default=False,
            help="Ignorar el intervalo configurado y refrescar todos los movimientos.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            dest="dry_run",
            default=False,
            help="Solo mostrar qué se actualizaría, sin consultar Correo Argentino.",
        )
        parser.add_argument(
            "--delay",
            type=float,
            default=2.0,
            help="Segundos de espera entre consultas (default: 2.0).",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        sync_all = options["sync_all"]
        delay = max(0.5, options["delay"])

        # ── Leer configuración ──
        cfg = ConfiguracionIntegraciones.get_solo()
        if not cfg.correo_sync_enabled and not sync_all and not dry_run:
            self.stdout.write(
                self.style.WARNING(
                    "Sincronización automática deshabilitada. "
                    "Usá --all para forzar o habilitala en Ajustes → Integraciones."
                )
            )
            return

        interval_minutes = (
            cfg.correo_sync_interval_minutes
            if cfg.correo_sync_interval_minutes > 0
            else 60
        )

        # ── Buscar movimientos con tracking ──
        qs = MovimientoEnvio.objects.filter(
            numero_seguimiento__gt="",
        ).select_related("pedido")

        if not sync_all:
            # Solo los que no se consultaron, o se consultaron hace más de interval_minutes
            from django.db.models import Q
            cutoff = timezone.now() - timedelta(minutes=interval_minutes)
            qs = qs.filter(
                Q(correo_consultado_en__isnull=True) | Q(correo_consultado_en__lt=cutoff)
            )

        total = qs.count()
        if total == 0:
            self.stdout.write(self.style.SUCCESS("No hay movimientos pendientes de sincronizar."))
            return

        self.stdout.write(
            self.style.NOTICE(
                f"Se sincronizarán {total} movimiento(s) de Correo Argentino..."
            )
        )

        if dry_run:
            for mov in qs.iterator(chunk_size=50):
                label = mov.get_estado_display()
                self.stdout.write(
                    f"  [DRY-RUN] Mov #{mov.pk} — "
                    f"Pedido #{mov.pedido_id} ({label}) — "
                    f"Tracking: {mov.numero_seguimiento}"
                )
            self.stdout.write(self.style.SUCCESS(f"Dry-run: {total} movimiento(s) listados."))
            return

        # ── Ejecutar consultas ──
        ok_count = 0
        error_count = 0
        for i, mov in enumerate(qs.iterator(chunk_size=50), start=1):
            label = mov.get_estado_display()
            tracking = mov.numero_seguimiento

            self.stdout.write(
                f"  [{i}/{total}] Mov #{mov.pk} — Pedido #{mov.pedido_id} "
                f"({label}) — {tracking} ...",
                ending="",
            )
            self.stdout.flush()

            try:
                resultado = consultar_estado(tracking)
            except Exception as exc:
                logger.exception(f"Error inesperado consultando tracking {tracking}")
                resultado = {
                    "estado": "",
                    "eventos": [],
                    "consultado_en": timezone.now(),
                    "error": f"Error interno: {exc}"[:240],
                }

            mov.correo_estado = (resultado.get("estado") or "")[:120]
            mov.correo_eventos_json = resultado.get("eventos") or []
            mov.correo_consultado_en = resultado.get("consultado_en") or timezone.now()
            mov.correo_error = (resultado.get("error") or "")[:255]

            try:
                mov.save(update_fields=[
                    "correo_estado",
                    "correo_eventos_json",
                    "correo_consultado_en",
                    "correo_error",
                ])
            except Exception as exc:
                logger.exception(f"Error guardando MovimientoEnvio #{mov.pk}")
                self.stdout.write(
                    self.style.ERROR(f" ERROR al guardar: {exc}")
                )
                error_count += 1
                continue

            if mov.correo_error:
                self.stdout.write(
                    self.style.WARNING(f" {mov.correo_error[:60]}")
                )
                error_count += 1
            else:
                estado_texto = mov.correo_estado[:60] if mov.correo_estado else "sin eventos"
                self.stdout.write(
                    self.style.SUCCESS(f" OK — {estado_texto}")
                )
                ok_count += 1

            # Delay entre consultas para no saturar a Correo Argentino
            if i < total:
                time.sleep(delay)

        # ── Resumen ──
        summary_parts = []
        if ok_count:
            summary_parts.append(f"{ok_count} actualizado(s)")
        if error_count:
            summary_parts.append(f"{error_count} con error(es)")

        summary = ", ".join(summary_parts) if summary_parts else "sin resultados"
        self.stdout.write(
            self.style.SUCCESS(f"Sincronización completada: {summary}.")
        )
