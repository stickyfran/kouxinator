"""Cálculo unificado de costos por línea de pedido para reportes."""
from __future__ import annotations

from decimal import Decimal


def insumos_unitario_modelo(modelo, dolar: Decimal) -> Decimal:
    if not modelo:
        return Decimal('0')
    total = Decimal('0')
    for mi in modelo.modelo_insumos.all():
        c = mi.insumo.costo_unitario * dolar if mi.insumo.moneda == 'USD' else mi.insumo.costo_unitario
        total += mi.cantidad * c
    return total


def triple_costos_detalle_reporte(detalle, dolar: Decimal, modelo_insumo_cache: dict) -> tuple[Decimal, Decimal, Decimal]:
    """
    Devuelve (insumos, corte, confección) para una línea de DetallePedido.

    Si la suma de costos manuales > 0, se usan solo esos (reemplazan el cálculo por unidad/modelo).
    Si no, se derivan de UnidadFisica + insumos del modelo (si hay).
    """
    ins_m = detalle.costo_insumos_manual or Decimal('0')
    cr_m = detalle.costo_corte_manual or Decimal('0')
    cf_m = detalle.costo_confeccion_manual or Decimal('0')
    if (ins_m + cr_m + cf_m) > 0:
        return ins_m, cr_m, cf_m

    u = getattr(detalle, 'unidad_fisica', None)
    if not u:
        return Decimal('0'), Decimal('0'), Decimal('0')

    corte = u.costo_corte_real or Decimal('0')
    confeccion = u.costo_confeccion_real or Decimal('0')

    modelo = getattr(u, 'modelo', None)
    mid = getattr(u, 'modelo_id', None)
    insumos = Decimal('0')
    if mid:
        if mid not in modelo_insumo_cache:
            modelo_insumo_cache[mid] = insumos_unitario_modelo(modelo, dolar)
        insumos = modelo_insumo_cache[mid]

    return insumos, corte, confeccion
