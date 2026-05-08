"""
Cancelación de producción asociada a un Pedido.

Regla de negocio:
- Si un pedido se cancela y tiene ítems "a producir" o "libres" (crean UnidadFisica en producción),
  hay que cancelar el proceso de taller SI la unidad todavía NO llegó a una etapa "fabricada".
- No cancelar si ya está en:
  - CORTE_LISTO (Corte en stock)
  - CONFECCION
  - STOCK
  - VENDIDO
"""

from django.db import transaction

from produccion.models import UnidadFisica
from ventas.models import DetallePedido


ESTADOS_FABRICADOS = {'CORTE_LISTO', 'CONFECCION', 'STOCK', 'VENDIDO'}


def cancelar_produccion_pedido(pedido, usuario=None):
    """
    Soft-delete:
    - DetallePedido (para que no cuente en totales y quede historial)
    - UnidadFisica (para que no siga en pipeline/taller)

    Solo aplica a unidades de producción ligadas al pedido (u.pedido=pedido) que NO estén fabricadas.
    Retorna (unidades_canceladas, detalles_cancelados).
    """
    if not pedido:
        return (0, 0)

    # Unidades creadas para producir (o libres) tienen FK `pedido` en UnidadFisica.
    unidades_qs = (
        pedido.unidades_produccion
        .filter(is_deleted=False)
        .exclude(estado_produccion__in=ESTADOS_FABRICADOS)
    )
    unidades = list(unidades_qs)
    if not unidades:
        return (0, 0)

    unidad_ids = [u.pk for u in unidades]
    detalles = list(
        DetallePedido.objects.filter(pedido=pedido, is_deleted=False, unidad_fisica_id__in=unidad_ids)
    )

    with transaction.atomic():
        # Primero soft-delete detalles (queda historial del pedido y se recalcula total)
        for d in detalles:
            d.soft_delete(user=usuario)

        # Luego soft-delete unidades (las saca de vistas operativas/pipeline)
        for u in unidades:
            u.soft_delete(user=usuario)

    return (len(unidades), len(detalles))

