"""Management command: sync ML claims from WordPress plugin.

Uso:
    python manage.py sync_ml_claims [--dry-run]

Obtiene reclamos de Mercado Libre desde el plugin de WordPress
y los vincula a los pedidos locales correspondientes.
"""
from __future__ import annotations

import logging
from argparse import ArgumentParser

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.http import HttpRequest
from django.utils import timezone

from integrations.mercadolibre_pull import MLPullConfig, mark_claim_processed, pull_claims
from ventas.models import MLOrderClaim, PedidoExternoVinculo

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Sincroniza reclamos de Mercado Libre desde el plugin WP."

    def add_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo mostrar qué reclamos se sincronizarían, sin modificar nada.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Cantidad máxima de reclamos a procesar (default: 50).",
        )

    def handle(self, *args, **options):
        dry_run = options.get("dry_run", False)
        limit = max(1, min(100, options.get("limit", 50)))

        # ── Config ──
        try:
            cfg = MLPullConfig.from_db()
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error de configuración: {e}"))
            return

        # ── Pull claims ──
        self.stdout.write(self.style.NOTICE("Consultando reclamos ML pendientes..."))
        try:
            data = pull_claims(cfg, limit=limit)
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error al obtener reclamos: {e}"))
            return

        claims = data.get("claims") or []
        total = data.get("total", 0)
        self.stdout.write(f"Total reclamos: {total}. Procesando: {len(claims)}.")

        if not claims:
            self.stdout.write(self.style.SUCCESS("No hay reclamos pendientes."))
            return

        # ── Process each claim ──
        synced = 0
        skipped = 0
        errors = 0

        for claim in claims:
            ml_claim_id = claim.get("ml_claim_id", "")
            ml_order_id = claim.get("ml_order_id", "")
            claim_type = claim.get("type", "")
            claim_status = claim.get("status", "")

            if not ml_claim_id or not ml_order_id:
                skipped += 1
                continue

            # Buscar vínculo local
            vinculo = PedidoExternoVinculo.objects.filter(
                source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
                external_id=ml_order_id,
            ).select_related('pedido').first()

            if not vinculo:
                self.stdout.write(self.style.WARNING(
                    f"    ⚠️ ML Order {ml_order_id} no importado aún. Omitiendo claim {ml_claim_id}."
                ))
                skipped += 1
                continue

            self.stdout.write(
                f"  🗳️ Claim #{ml_claim_id}: {claim_type}/{claim_status} → Pedido #{vinculo.pedido_id}"
            )

            if dry_run:
                synced += 1
                continue

            try:
                # Extraer fecha real del claim (date_created viene del WP, que es
                # el momento en que se guardó por primera vez en la tabla local,
                # más cercano a la fecha real de ML que timezone.now()).
                date_created_raw = claim.get('date_created')
                if date_created_raw:
                    try:
                        from django.utils.dateparse import parse_datetime
                        dt = parse_datetime(str(date_created_raw))
                        if not dt:
                            dt = datetime.fromisoformat(str(date_created_raw))
                        if timezone.is_naive(dt):
                            dt = timezone.make_aware(dt, timezone.utc)
                        date_created = dt
                    except Exception:
                        date_created = timezone.now()
                else:
                    date_created = timezone.now()

                # Crear o actualizar claim
                obj, created = MLOrderClaim.objects.update_or_create(
                    ml_claim_id=ml_claim_id,
                    ml_order_id=ml_order_id,
                    defaults={
                        'pedido': vinculo.pedido,
                        'claim_type': claim_type,
                        'status': claim_status,
                        'date_created': date_created,
                        'raw_json': claim,
                    },
                )

                # ── Notificación automática para nuevos reclamos ──
                if created:
                    try:
                        from notificaciones.models import Notificacion
                        tipo_label = {
                            'cancel_order': 'Cancelación',
                            'return': 'Devolución',
                            'exchange': 'Cambio',
                            'complain': 'Queja',
                        }.get(claim_type, claim_type)
                        Notificacion.objects.create(
                            tipo='NUEVO_RECLAMO_ML',
                            titulo=f'Nuevo reclamo ML: {tipo_label} — Pedido #{vinculo.pedido_id}',
                            mensaje=(
                                f'ML Claim #{ml_claim_id} ({tipo_label}, {claim_status}) '
                                f'en Pedido #{vinculo.pedido_id} (ML #{ml_order_id}).'
                            ),
                            enlace='/ventas/importaciones/mercadolibre/reclamos/',
                        )
                    except Exception:
                        pass  # Non-critical

                # Marcar como procesado en WP
                mark_claim_processed(cfg, ml_claim_id)
                synced += 1

            except Exception as e:
                self.stderr.write(self.style.ERROR(f"    Error: {e}"))
                errors += 1

        # ── Summary ──
        self.stdout.write("=" * 50)
        if dry_run:
            self.stdout.write(self.style.WARNING(f"DRY-RUN: {synced} sincronizarían, {skipped} omitidos, {errors} errores."))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Sincronizados: {synced}, omitidos: {skipped}, errores: {errors}."
            ))
