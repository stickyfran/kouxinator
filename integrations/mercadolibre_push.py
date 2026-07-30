from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Iterable

from integrations.mercadolibre_pull import MLPullConfig, MLPullError, bulk_update_prices


def get_ml_commission_for_listing_type(listing_type_id: str | None = None) -> Decimal:
    """Devuelve la comisión de ML según el tipo de publicación (gold_pro -> Premium, gold_special -> Clásica)."""
    try:
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        if listing_type_id == "gold_pro":
            return Decimal(str(cfg.ml_comision_premium_porcentaje or "33.00"))
        elif listing_type_id == "gold_special":
            return Decimal(str(cfg.ml_comision_clasica_porcentaje or "16.50"))
        else:
            return Decimal(str(cfg.ml_comision_clasica_porcentaje or cfg.ml_comision_porcentaje or "16.50"))
    except Exception:
        if listing_type_id == "gold_pro":
            return Decimal("33.00")
        return Decimal("16.50")


def _ml_sync_canal_metodo_comision(listing_type_id: str | None = None) -> tuple[str, str, Decimal]:
    """Lee ML_SYNC_CANAL, ML_SYNC_METODO_PAGO y la comisión correspondiente según el listing_type_id."""
    comision = get_ml_commission_for_listing_type(listing_type_id)
    try:
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        canal = (cfg.ml_sync_canal or "").strip()
        metodo = (cfg.ml_sync_metodo_pago or "").strip()
        if canal and metodo:
            return canal, metodo, comision
    except Exception:
        pass
    return (
        (os.getenv("ML_SYNC_CANAL") or "MercadoLibre").strip(),
        (os.getenv("ML_SYNC_METODO_PAGO") or "Transferencia").strip(),
        comision,
    )


def ml_price_for_precio_lista(
    precio_lista: Decimal | str,
    custom_comision_pct: Decimal | str | None = None,
    listing_type_id: str | None = None,
) -> Decimal:
    """
    Calcula el precio final a publicar en MercadoLibre.

    Fórmula:
      1. Obtiene porcentaje de aumento desde EsquemaPrecioCanal (canal MercadoLibre, método p/defecto)
      2. precio_con_markup = precio_lista * (1 + %_efectivo / 100)
      3. Ajusta para absorber la comisión de ML:
         precio_ml = precio_con_markup / (1 - %_comision / 100)
    
    Ejemplo:
      precio_lista = 10,000 ARS
      markup = 45% -> 14,500 ARS
      comisión ML = 13% -> 14,500 / (1 - 0.13) = 14,500 / 0.87 = 16,666.67 ARS
    """
    from ventas.models import CanalVenta, EsquemaPrecioCanal, MetodoPago

    canal_nombre, metodo_nombre, default_comision = _ml_sync_canal_metodo_comision(listing_type_id)
    comision_pct = Decimal(str(custom_comision_pct)) if custom_comision_pct is not None else default_comision

    # Prevenir división por cero si la comisión es 100% o superior
    if comision_pct >= Decimal("100"):
        comision_pct = Decimal("99.99")

    canal = CanalVenta.objects.filter(nombre__iexact=canal_nombre, is_deleted=False).first()
    if not canal:
        # Fallback si no existe canal 'MercadoLibre' explícito: usar precio lista directamente
        precio_con_markup = Decimal(precio_lista)
    else:
        metodo = MetodoPago.objects.filter(nombre__iexact=metodo_nombre, activo=True).first()
        if not metodo:
            esquema = EsquemaPrecioCanal.objects.filter(canal=canal, is_deleted=False).first()
        else:
            esquema = EsquemaPrecioCanal.objects.filter(canal=canal, metodo_pago=metodo, is_deleted=False).first()

        porcentaje = esquema.porcentaje_efectivo if esquema else Decimal("0")
        precio_con_markup = Decimal(precio_lista) * (Decimal("1") + (Decimal(porcentaje) / Decimal("100")))

    # Ajuste por comisión ML: P_final = P_markup / (1 - comision/100)
    factor_comision = Decimal("1") - (comision_pct / Decimal("100"))
    if factor_comision <= Decimal("0"):
        factor_comision = Decimal("0.0001")

    precio_final = precio_con_markup / factor_comision
    return precio_final.quantize(Decimal("0.01"))


def aggregate_ml_items_by_item_id(
    modelos: Iterable[Any],
) -> tuple[list[dict], int, dict[str, set[str]]]:
    """
    Une publicaciones de MercadoLibre via ModeloMercadoLibre.
    Para cada Modelo que posea vínculos con ML, calcula el precio final ML.

    Returns:
        items para bulk_update_prices, cantidad de modelos omitidos sin vínculo, dict de conflictos de precio.
    """
    from ventas.models import ModeloMercadoLibre

    by_target: dict[tuple[str, str | None], Decimal] = {}
    conflicts: dict[str, set[str]] = {}
    skipped = 0

    for m in modelos:
        links = ModeloMercadoLibre.objects.filter(modelo=m)
        if not links.exists():
            skipped += 1
            continue

        price = ml_price_for_precio_lista(m.precio_lista)

        for link in links:
            ml_id = str(link.ml_item_id).strip()
            var_id = str(link.ml_variation_id).strip() if link.ml_variation_id else None
            if not ml_id:
                continue

            target_key = (ml_id, var_id)
            if target_key not in by_target:
                by_target[target_key] = price
            elif by_target[target_key] != price:
                conflicts.setdefault(ml_id, set()).add(str(by_target[target_key]))
                conflicts[ml_id].add(str(price))

    items = []
    for (ml_id, var_id), price in by_target.items():
        it: dict[str, Any] = {"ml_item_id": ml_id, "price": f"{price:.2f}"}
        if var_id:
            it["ml_variation_id"] = var_id
        items.append(it)

    return items, skipped, conflicts


def run_ml_price_push_for_queryset(
    modelos: Iterable[Any],
    *,
    dry_run: bool = False,
) -> tuple[dict, list[dict], int, dict[str, set[str]]]:
    """
    Calcula items y ejecuta bulk_update_prices hacia MercadoLibre.
    Returns: (respuesta api, items_enviados, skipped, conflicts)
    """
    items, skipped, conflicts = aggregate_ml_items_by_item_id(modelos)
    if not items:
        return {}, items, skipped, conflicts

    cfg = MLPullConfig.from_db()
    res = bulk_update_prices(cfg, items, dry_run=dry_run)
    return res, items, skipped, conflicts


def single_modelo_ml_price_push(modelo: Any, dry_run: bool = False) -> tuple[dict, Decimal]:
    """
    Push de precio para un solo modelo hacia todas sus publicaciones / variaciones de ML.
    """
    from ventas.models import ModeloMercadoLibre

    links = list(ModeloMercadoLibre.objects.filter(modelo=modelo))
    if not links:
        raise MLPullError(f"El modelo '{modelo.nombre}' no tiene vínculo con MercadoLibre (ModeloMercadoLibre).")

    price = ml_price_for_precio_lista(modelo.precio_lista)
    items = []
    for link in links:
        it: dict[str, Any] = {"ml_item_id": link.ml_item_id, "price": f"{price:.2f}"}
        if link.ml_variation_id:
            it["ml_variation_id"] = link.ml_variation_id
        items.append(it)

    cfg = MLPullConfig.from_db()
    res = bulk_update_prices(cfg, items, dry_run=dry_run)
    return res, price
