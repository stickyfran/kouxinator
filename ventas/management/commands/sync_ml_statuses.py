"""Management command: sync ML order statuses from WordPress plugin.

Uso:
    python manage.py sync_ml_statuses [--since "2026-06-18 00:00:00"] [--dry-run]

Sincroniza los estados de pedidos ML importados con los cambios reportados
por la API de Mercado Libre via el plugin de WordPress.

Mapeo de estados:
    confirmed        → En Producción
    paid             → En Producción
    ready_to_ship    → Listo para Enviar
    shipped          → Enviado
    delivered        → Entregado
    cancelled        → Cancelado
    payment_required → Pendiente de Pago
"""
from __future__ import annotations

import logging
from argparse import ArgumentParser
from datetime import datetime

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from auditoria.utils import audit_editar, snapshot
from integrations.mercadolibre_pull import MLPullConfig, pull_status_updates
from ventas.models import EstadoPedido, PedidoExternoVinculo

logger = logging.getLogger(__name__)

# Mapeo de estados ML → Estados de envío Kouxinator
ML_STATUS_TO_ENVIO = {
    'ready_to_ship': 'ENVIAR',
    'shipped': 'EN_CAMINO',
    'delivered': 'ENTREGADO',
    'cancelled': 'DEVOLUCION',
    'refunded': 'DEVOLUCION',
}

# Fallback para estados de orden previos al envío (pagos, confirmaciones)
ML_STATUS_TO_LOGISTICO_FALLBACK = {
    'confirmed': 'En Producción',
    'paid': 'En Producción',
    'payment_required': 'Pendiente de Pago',
    'payment_in_process': 'Pendiente de Pago',
    'partially_refunded': 'En Producción',
}


class Command(BaseCommand):
    help = "Sincroniza estados de pedidos ML desde el plugin WP."

    def add_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            "--since",
            type=str,
            default=None,
            help="ISO datetime: solo cambios después de esta fecha (default: última sync).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo mostrar qué se actualizaría, sin modificar nada.",
        )
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="ID del usuario que figura como responsable (default: superuser).",
        )

    def handle(self, *args, **options):
        dry_run = options.get("dry_run", False)
        user_id = options.get("user_id")
        since_param = options.get("since")

        # ── Config ──
        try:
            cfg = MLPullConfig.from_db()
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error de configuración: {e}"))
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

        request = HttpRequest()
        request.method = 'POST'
        request.path = '/sync_ml_statuses/'
        request.user = user

        # ── Determinar last_sync ──
        if not since_param:
            # Buscar la última sync en cualquier vínculo
            last = PedidoExternoVinculo.objects.filter(
                source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            ).order_by('-ml_last_sync_at').values_list('ml_last_sync_at', flat=True).first()
            if last:
                since_param = last.strftime('%Y-%m-%d %H:%M:%S')
            else:
                since_param = None

        # ── Pull status updates ──
        self.stdout.write(self.style.NOTICE("Consultando cambios de status ML..."))
        try:
            data = pull_status_updates(cfg, since=since_param, limit=100)
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error al obtener status updates: {e}"))
            return

        updates = data.get("updates") or []
        total = data.get("total", 0)
        self.stdout.write(f"Total cambios: {total}. Procesando: {len(updates)}.")

        if not updates:
            self.stdout.write(self.style.SUCCESS("No hay cambios de status pendientes."))
            return

        # ── Process each update ──
        updated = 0
        skipped = 0
        errors = 0

        for upd in updates:
            ml_order_id = upd.get("ml_order_id", "")
            new_status = upd.get("status", "")
            if not ml_order_id or not new_status:
                skipped += 1
                continue

            # Buscar vínculo
            vinculo = PedidoExternoVinculo.objects.filter(
                source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
                external_id=ml_order_id,
            ).select_related('pedido').first()

            if not vinculo:
                # No importado aún → skip (se maneja en pull_ml_orders)
                skipped += 1
                continue

            old_status = vinculo.ml_last_status or '(ninguno)'
            if vinculo.ml_last_status == new_status:
                # Sin cambio real
                skipped += 1
                continue

            # Determinar nuevo estado logístico o de envío
            nuevo_envio = ML_STATUS_TO_ENVIO.get(new_status)
            fallback_logistico = ML_STATUS_TO_LOGISTICO_FALLBACK.get(new_status)

            if not nuevo_envio and not fallback_logistico:
                self.stdout.write(self.style.WARNING(
                    f"    ⚠️ Status ML '{new_status}' no tiene mapeo definido."
                ))
                skipped += 1
                continue

            self.stdout.write(
                f"  🏷️ ML #{ml_order_id}: {old_status} → {new_status}"
            )

            if dry_run:
                updated += 1
                continue

            try:
                with transaction.atomic():
                    pedido = vinculo.pedido
                    antes = snapshot(pedido)

                    if nuevo_envio:
                        from ventas.models import sincronizar_estado_logistico, MovimientoEnvio
                        
                        if pedido.estado_envio != nuevo_envio:
                            pedido.estado_envio = nuevo_envio
                            pedido.save(update_fields=['estado_envio'])
                            
                            MovimientoEnvio.objects.create(
                                pedido=pedido,
                                estado=nuevo_envio,
                                notas=f"Actualizado automáticamente desde Mercado Libre (status: {new_status})",
                            )
                            
                            # Actualiza el estado_logistico basandose en el diccionario ENVIO_A_LOGISTICO
                            sincronizar_estado_logistico(pedido, nuevo_envio, save=True)
                    elif fallback_logistico:
                        # Buscar o crear el EstadoPedido para fallbacks (En Producción, Pendiente)
                        estado_obj, _ = EstadoPedido.objects.get_or_create(
                            nombre=fallback_logistico,
                            defaults={
                                'color': self._color_for_status(new_status),
                                'icono': self._icono_for_status(new_status),
                            },
                        )
                        pedido.estado_logistico = estado_obj
                        pedido.save(update_fields=['estado_logistico'])

                    audit_editar(request, pedido, antes)

                    # ── Notificación automática de cambio de status ──
                    try:
                        from notificaciones.models import Notificacion
                        Notificacion.objects.create(
                            tipo='INFO',
                            titulo=f'Status ML actualizado: Pedido #{pedido.pk}',
                            mensaje=(
                                f'Pedido #{pedido.pk} (ML #{ml_order_id}): '
                                f'{old_status} → {new_status}.'
                            ),
                            enlace=f'/ventas/pedidos/{pedido.pk}/',
                        )
                    except Exception:
                        pass  # Non-critical

                    # Actualizar vínculo
                    vinculo.ml_last_status = new_status
                    vinculo.ml_last_sync_at = timezone.now()
                    vinculo.save(update_fields=['ml_last_status', 'ml_last_sync_at'])

                updated += 1

            except Exception as e:
                self.stderr.write(self.style.ERROR(f"    Error actualizando {ml_order_id}: {e}"))
                errors += 1

        # ── Summary ──
        self.stdout.write("=" * 50)
        if dry_run:
            self.stdout.write(self.style.WARNING(f"DRY-RUN: {updated} actualizarían, {skipped} omitidos, {errors} errores."))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Actualizados: {updated}, omitidos: {skipped}, errores: {errors}."
            ))

    def _color_for_status(self, status: str) -> str:
        colors = {
            'paid': '#22c55e',
            'confirmed': '#6366f1',
            'ready_to_ship': '#f59e0b',
            'shipped': '#3b82f6',
            'delivered': '#16a34a',
            'cancelled': '#ef4444',
            'payment_required': '#f97316',
        }
        return colors.get(status, '#6b7280')

    def _icono_for_status(self, status: str) -> str:
        iconos = {
            'paid': 'fa-check-circle',
            'confirmed': 'fa-clock',
            'ready_to_ship': 'fa-box',
            'shipped': 'fa-truck',
            'delivered': 'fa-home',
            'cancelled': 'fa-times-circle',
            'payment_required': 'fa-credit-card',
        }
        return iconos.get(status, 'fa-tag')
