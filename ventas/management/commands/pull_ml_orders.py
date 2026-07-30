"""Management command: pull ML orders from WordPress plugin and import them.

Uso:
    python manage.py pull_ml_orders [--dry-run] [--limit 50]

El comando:
1. Obtiene órdenes ML pendientes desde el plugin de WordPress.
2. Para cada una, intenta importarla usando la lógica existente de import_mercadolibre_order().
3. Si la importación es exitosa, marca la orden como procesada en el plugin WP.

Requiere:
- ConfiguracionIntegraciones con ml_pull_url, ml_pull_api_key, ml_pull_api_secret configurados.
- Un usuario con permisos para pasar como `request.user` (opcional, usa admin).
"""
from __future__ import annotations

import logging
from argparse import ArgumentParser

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from integrations.mercadolibre_pull import MLPullConfig, pull_orders, mark_processed
from ventas.external_import_services import import_mercadolibre_order

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Pull de órdenes Mercado Libre desde el plugin WP e importación local."

    def add_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo mostrar qué órdenes se importarían, sin modificar nada.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Cantidad máxima de órdenes a procesar (default: 50).",
        )
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="ID del usuario que figura como responsable de la importación (default: superuser).",
        )

    def handle(self, *args, **options):
        dry_run = options.get("dry_run", False)
        limit = max(1, min(100, options.get("limit", 50)))
        user_id = options.get("user_id")

        # ── Config ──
        try:
            cfg = MLPullConfig.from_db()
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error de configuración: {e}"))
            self.stderr.write(self.style.WARNING(
                "Configurá ML Pull en Django Admin → Configuración de Integraciones "
                "(ml_pull_url, ml_pull_api_key, ml_pull_api_secret)"
            ))
            return

        # ── User ──
        User = get_user_model()
        if user_id:
            user = User.objects.filter(pk=user_id, is_active=True).first()
            if not user:
                self.stderr.write(self.style.ERROR(f"Usuario con ID {user_id} no encontrado."))
                return
        else:
            user = User.objects.filter(is_superuser=True, is_active=True).order_by("pk").first()
            if not user:
                self.stderr.write(self.style.ERROR("No hay superusuario activo. Usá --user-id."))
                return

        # Crear un request simulado para auditoría
        from django.http import HttpRequest
        request = HttpRequest()
        request.method = 'POST'
        request.path = '/pull_ml_orders/'
        request.user = user

        # ── Pull orders ──
        self.stdout.write(self.style.NOTICE(f"Consultando órdenes ML pendientes desde WP..."))
        try:
            data = pull_orders(cfg, offset=0, limit=limit)
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error al obtener órdenes: {e}"))
            return

        orders = data.get("orders") or []
        total = data.get("total", 0)
        self.stdout.write(f"Total pendientes: {total}. Procesando: {len(orders)}.")

        if not orders:
            self.stdout.write(self.style.SUCCESS("No hay órdenes pendientes para importar."))
            return

        # ── Import each ──
        imported = 0
        skipped = 0
        errors = 0

        for order_data in orders:
            ml_order_id = order_data.get("ml_order_id", "")
            if not ml_order_id:
                skipped += 1
                continue

            self.stdout.write(f"  📦 Procesando orden ML #{ml_order_id}...")

            # Usar raw_json del list endpoint si está disponible, sino fetch detalle
            full_order = order_data.get("raw_json")
            if not full_order:
                try:
                    from integrations.mercadolibre_pull import pull_order_detail
                    detail = pull_order_detail(cfg, ml_order_id)
                    full_order = detail.get("order", {})
                except Exception as e:
                    self.stderr.write(self.style.ERROR(f"    Error obteniendo detalle: {e}"))
                    errors += 1
                    continue

            if not full_order:
                self.stderr.write(self.style.WARNING(f"    Orden {ml_order_id} sin datos completos. Omitiendo."))
                skipped += 1
                continue

            try:
                pedido, warnings = import_mercadolibre_order(
                    request=request,
                    order=full_order,
                    dry_run=dry_run,
                    allow_partial=True,
                )
            except ValueError as e:
                self.stderr.write(self.style.ERROR(f"    Error: {e}"))
                errors += 1
                continue
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"    Error inesperado: {e}"))
                errors += 1
                continue

            if dry_run:
                self.stdout.write(self.style.WARNING(
                    f"    [DRY-RUN] Se importaría correctamente. Warnings: {warnings}"
                ))
                imported += 1
                continue

            if pedido:
                self.stdout.write(self.style.SUCCESS(
                    f"    ✅ Importado → Pedido #{pedido.pk}. Warnings: {warnings}"
                ))
                # ── Notificación automática ──
                try:
                    from notificaciones.models import Notificacion
                    buyer = (full_order.get('buyer') or {})
                    buyer_nick = buyer.get('nickname', 'Cliente ML')
                    total = full_order.get('total_amount', 0)
                    currency = full_order.get('currency_id', 'ARS')
                    Notificacion.objects.create(
                        tipo='INFO',
                        titulo=f'Nuevo pedido Mercado Libre #{ml_order_id}',
                        mensaje=(
                            f'Importado como Pedido #{pedido.pk}. '
                            f'Comprador: {buyer_nick}. '
                            f'Total: {currency} {total}.'
                        ),
                        enlace=f'/ventas/pedidos/{pedido.pk}/',
                    )
                except Exception:
                    pass  # Non-critical, don't block import
                # Marcar como procesado en WP
                try:
                    mark_processed(cfg, ml_order_id)
                except Exception as e:
                    self.stderr.write(self.style.WARNING(
                        f"    ⚠️ Orden importada pero no se pudo marcar como procesada en WP: {e}"
                    ))
                imported += 1
            else:
                # Ya importado anteriormente (PedidoExternoVinculo existente)
                msg = warnings[0] if warnings else "Ya importado."
                self.stdout.write(self.style.WARNING(f"    🔄 {msg}"))
                # Aún así marcar como procesado
                try:
                    mark_processed(cfg, ml_order_id)
                except Exception:
                    pass
                skipped += 1

        # ── Summary ──
        self.stdout.write("=" * 50)
        if dry_run:
            self.stdout.write(self.style.WARNING(f"DRY-RUN: {imported} procesarían, {skipped} omitidas, {errors} errores."))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Importadas: {imported}, omitidas: {skipped}, errores: {errors}."
            ))
