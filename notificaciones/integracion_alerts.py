"""
Genera notificaciones para nuevos pedidos de Mercado Libre y WooCommerce
pendientes de importar.

Requiere: integrations.mercadolibre_pull (ML), ventas.models (PedidoExternoVinculo)
"""
import logging

from .models import Notificacion

logger = logging.getLogger('koux_flexible.notificaciones')


def generar_alerta_nuevos_ml(max_notificar=5):
    """
    Detecta órdenes ML no importadas aún y genera notificaciones NUEVO_PEDIDO_ML.
    Consulta al WP plugin por órdenes pendientes y filtra las ya procesadas.
    """
    from integrations.mercadolibre_pull import MLPullConfig, ml_pull_orders
    from ventas.models import PedidoExternoVinculo, PedidoExternoIgnorado

    try:
        cfg = MLPullConfig.from_db()
        if not cfg.enabled:
            return 0

        orders = ml_pull_orders(cfg)
        if not orders:
            return 0

        # IDs ya importados o ignorados
        imported_ids = set(
            PedidoExternoVinculo.objects.filter(
                fuente='mercadolibre'
            ).values_list('external_id', flat=True)
        )
        ignored_ids = set(
            PedidoExternoIgnorado.objects.filter(
                fuente='mercadolibre'
            ).values_list('external_id', flat=True)
        )

        # Títulos de notificaciones no leídas existentes para no duplicar
        existing_titles = set(
            Notificacion.objects.filter(
                tipo='NUEVO_PEDIDO_ML', leida=False
            ).values_list('titulo', flat=True)
        )

        count = 0
        for order in orders[:max_notificar]:
            oid = str(order.get('id', ''))
            if oid in imported_ids or oid in ignored_ids:
                continue
            titulo = f'Nuevo pedido ML #{oid}'
            if titulo in existing_titles:
                continue
            Notificacion.objects.create(
                tipo='NUEVO_PEDIDO_ML',
                titulo=titulo,
                mensaje=f'Hay un nuevo pedido de Mercado Libre sin importar (ID: {oid}).',
                enlace='/ventas/importaciones/mercadolibre/',
            )
            count += 1

        return count

    except Exception as e:
        logger.warning(f'Error generando alertas ML: {e}')
        return 0


def generar_alerta_nuevos_woo(max_notificar=5):
    """
    Detecta órdenes WooCommerce no importadas aún y genera notificaciones NUEVO_PEDIDO_WOO.
    """
    from ventas.import_views import woo_pending_count_api  # reutiliza la lógica existente
    from ventas.models import PedidoExternoVinculo, PedidoExternoIgnorado
    from integrations.mercadolibre_pull import MLPullConfig

    try:
        cfg = MLPullConfig.from_db()
        if not cfg.enabled or not cfg.woo_orders_endpoint:
            return 0

        # Obtener órdenes Woo pendientes desde el WP plugin
        import requests
        from integrations.mercadolibre_pull import _headers
        from integrations.mercadolibre_pull import _url as ml_url

        resp = requests.get(
            ml_url(cfg, "/woo-orders"),
            headers=_headers(cfg, None),
            timeout=cfg.timeout_s,
        )
        if resp.status_code != 200:
            return 0

        orders = resp.json()
        if not orders or not isinstance(orders, list):
            return 0

        imported_ids = set(
            PedidoExternoVinculo.objects.filter(
                fuente='woocommerce'
            ).values_list('external_id', flat=True)
        )
        ignored_ids = set(
            PedidoExternoIgnorado.objects.filter(
                fuente='woocommerce'
            ).values_list('external_id', flat=True)
        )

        existing_titles = set(
            Notificacion.objects.filter(
                tipo='NUEVO_PEDIDO_WOO', leida=False
            ).values_list('titulo', flat=True)
        )

        count = 0
        for order in orders[:max_notificar]:
            oid = str(order.get('id', order.get('ID', '')))
            if oid in imported_ids or oid in ignored_ids:
                continue
            titulo = f'Nuevo pedido Woo #{oid}'
            if titulo in existing_titles:
                continue
            Notificacion.objects.create(
                tipo='NUEVO_PEDIDO_WOO',
                titulo=titulo,
                mensaje=f'Hay un nuevo pedido de WooCommerce sin importar (ID: {oid}).',
                enlace='/ventas/importaciones/woocommerce/',
            )
            count += 1

        return count

    except Exception as e:
        logger.warning(f'Error generando alertas WooCommerce: {e}')
        return 0
