"""
Alineación depósito / FK pedido ↔ ítems en STOCK de un Pedido.

Cubre el caso donde el ítem llega a STOCK (o desde stock sin `unidad.pedido`),
el pedido tiene cliente Uruguay mayorista y la unidad quedó en "Pedidos" o sin FK;
o el cliente mayorista/depositó se cargó después de dar de alta la producción.
"""
from django.db import transaction

from produccion.models import Deposito, DepositoMovimiento
from ventas.models import DetallePedido


def deposito_destino_para_pedido_stock(pedido):
    """Misma regla que `UnidadFisica.avanzar_estado` al pasar a STOCK con pedido."""
    cliente = getattr(pedido, 'cliente', None)
    if (
        cliente
        and cliente.es_mayorista
        and cliente.deposito_id
    ):
        return cliente.deposito
    d, _ = Deposito.objects.get_or_create(
        nombre='Pedidos',
        defaults={
            'descripcion': 'Depósito automático para unidades de pedidos de producción',
        },
    )
    return d


def sincronizar_deposito_unidades_stock_pedido(pedido, usuario=None):
    """
    Para cada UnidadFisica en STOCK con detalle activo en este pedido:
    - Fija `unidad.pedido` al pedido.
    - Mueve `deposito` al esperado (depósito del mayorista o 'Pedidos').

    Retorna cuántas unidades se modificaron.
    """
    from ventas.models import Pedido

    if pedido is None:
        return 0
    pedido = (
        Pedido.objects.select_related('cliente__deposito')
        .filter(pk=pedido.pk)
        .first()
    )
    if not pedido:
        return 0

    destino = deposito_destino_para_pedido_stock(pedido)
    if not destino:
        return 0

    actualizadas = 0
    dets = (
        DetallePedido.objects.filter(pedido=pedido, is_deleted=False)
        .exclude(unidad_fisica__isnull=True)
        .select_related('unidad_fisica')
    )

    with transaction.atomic():
        for det in dets:
            u = det.unidad_fisica
            if u is None or u.is_deleted:
                continue
            if u.estado_produccion != 'STOCK':
                continue

            upd_fields = []
            if u.pedido_id != pedido.pk:
                u.pedido = pedido
                upd_fields.append('pedido')

            if u.deposito_id != destino.pk:
                if u.deposito_id:
                    DepositoMovimiento.objects.create(
                        deposito_id=u.deposito_id,
                        unidad_fisica=u,
                        tipo_movimiento='SALIDA',
                        usuario=usuario,
                        notas=f'Sincronización por Pedido #{pedido.pk}',
                    )
                u.deposito = destino
                upd_fields.append('deposito')
                DepositoMovimiento.objects.create(
                    deposito=destino,
                    unidad_fisica=u,
                    tipo_movimiento='ENTRADA',
                    usuario=usuario,
                    notas=f'Alineación reserva STOCK Pedido #{pedido.pk}',
                )

            if upd_fields:
                u.save(update_fields=list(dict.fromkeys(upd_fields)))
                actualizadas += 1

    return actualizadas
