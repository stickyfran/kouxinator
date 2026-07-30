# Data migration: merge "Transferencia" into "Efectivo" as "Efectivo/Transferencia"

from django.db import migrations
from decimal import Decimal


def merge_efectivo_transferencia(apps, schema_editor):
    MetodoPago = apps.get_model('ventas', 'MetodoPago')
    EsquemaPrecioCanal = apps.get_model('ventas', 'EsquemaPrecioCanal')
    Pedido = apps.get_model('ventas', 'Pedido')
    DetallePedido = apps.get_model('ventas', 'DetallePedido')
    PagoPedido = apps.get_model('ventas', 'PagoPedido')
    PagoProveedor = apps.get_model('produccion', 'PagoProveedor')
    RemitoMayorista = apps.get_model('ventas', 'RemitoMayorista')

    try:
        efectivo = MetodoPago.objects.get(nombre__iexact='Efectivo')
    except MetodoPago.DoesNotExist:
        efectivo = None

    try:
        transferencia = MetodoPago.objects.get(nombre__iexact='Transferencia')
    except MetodoPago.DoesNotExist:
        transferencia = None

    if not efectivo and not transferencia:
        return  # Nothing to merge

    # If only Transferencia exists, rename it
    if not efectivo and transferencia:
        transferencia.nombre = 'Efectivo/Transferencia'
        transferencia.save(update_fields=['nombre'])
        return

    # If only Efectivo exists, rename it
    if efectivo and not transferencia:
        efectivo.nombre = 'Efectivo/Transferencia'
        efectivo.save(update_fields=['nombre'])
        return

    # Both exist: merge Transferencia → Efectivo, then rename
    target = efectivo
    source = transferencia

    # Reassign FKs
    for model, fk_name in [
        (Pedido, 'metodo_pago'),
        (DetallePedido, 'metodo_pago'),
        (PagoPedido, 'metodo_pago'),
        (RemitoMayorista, 'metodo_pago'),
    ]:
        model.objects.filter(**{fk_name: source}).update(**{fk_name: target})

    # Reassign PagoProveedor (from produccion app)
    PagoProveedor.objects.filter(metodo_pago=source).update(metodo_pago=target)

    # Merge EsquemaPrecioCanal: keep target's schema if exists, otherwise transfer source's
    for esq in EsquemaPrecioCanal.objects.filter(metodo_pago=source):
        existing = EsquemaPrecioCanal.objects.filter(
            canal=esq.canal, metodo_pago=target
        ).first()
        if existing:
            # Keep the one with higher porcentaje (more conservative pricing)
            if esq.porcentaje > existing.porcentaje:
                existing.porcentaje = esq.porcentaje
                existing.ajuste = esq.ajuste
                existing.save(update_fields=['porcentaje', 'ajuste'])
            esq.delete()
        else:
            esq.metodo_pago = target
            esq.save(update_fields=['metodo_pago'])

    # Rename target
    target.nombre = 'Efectivo/Transferencia'
    target.save(update_fields=['nombre'])

    # Delete source (MetodoPago has no soft-delete)
    source.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0043_esquema_precio_ajuste'),
    ]

    operations = [
        migrations.RunPython(merge_efectivo_transferencia, migrations.RunPython.noop),
    ]
