from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable

import requests


class WooPushError(RuntimeError):
    pass


@dataclass(frozen=True)
class WooPushConfig:
    url: str
    api_key: str
    api_secret: str
    timeout_s: int = 25

    @staticmethod
    def from_env() -> "WooPushConfig":
        url = (os.getenv("WOO_PUSH_URL") or "").strip()
        api_key = (os.getenv("WOO_PUSH_API_KEY") or "").strip()
        api_secret = (os.getenv("WOO_PUSH_API_SECRET") or "").strip()
        if not url:
            raise WooPushError("Falta WOO_PUSH_URL (ej: https://www.koux.com.ar/wp-json/koux-sync/v1/prices)")
        if not api_key or not api_secret:
            raise WooPushError("Faltan WOO_PUSH_API_KEY / WOO_PUSH_API_SECRET (generadas en el plugin WP).")
        return WooPushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("WOO_PUSH_TIMEOUT_S") or "25"),
        )

    @staticmethod
    def from_db() -> "WooPushConfig":
        """Lee configuración desde la DB (ConfiguracionIntegraciones)."""
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        url = (cfg.woo_push_url or "").strip()
        api_key = (cfg.woo_push_api_key or "").strip()
        api_secret = (cfg.woo_push_api_secret or "").strip()
        if not url:
            # Fallback a env
            return WooPushConfig.from_env()
        if not api_key or not api_secret:
            return WooPushConfig.from_env()
        return WooPushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=cfg.woo_push_timeout_s or 25,
        )


def _sign(ts: int, body: str, secret: str) -> str:
    msg = f"{ts}\n{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def push_prices(
    cfg: WooPushConfig,
    items: Iterable[dict],
    *,
    dry_run: bool = False,
) -> dict:
    """
    items[]:
      - product_id (int)
      - sku (str) [opcional]
      - regular_price (Decimal|str)
    """
    payload = {"items": list(items), "dry_run": bool(dry_run)}
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    ts = int(time.time())
    sig = _sign(ts, body, cfg.api_secret)

    resp = requests.post(
        cfg.url,
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Koux-ApiKey": cfg.api_key,
            "X-Koux-Timestamp": str(ts),
            "X-Koux-Signature": sig,
        },
        timeout=cfg.timeout_s,
    )
    if resp.status_code < 200 or resp.status_code >= 300:
        raise WooPushError(f"Woo plugin respondió HTTP {resp.status_code}: {resp.text[:300]}")
    try:
        return resp.json()
    except Exception:
        raise WooPushError("Woo plugin devolvió JSON inválido.")


def build_item(product_id: int, sku: str | None, price: Decimal) -> dict:
    return {
        "product_id": int(product_id),
        "sku": str(sku or "").strip(),
        "regular_price": f"{Decimal(price):.2f}",
    }


def _woo_sync_canal_metodo() -> tuple[str, str]:
    """Lee WOO_SYNC_CANAL y WOO_SYNC_METODO_PAGO desde DB (o env como fallback)."""
    try:
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        canal = (cfg.woo_sync_canal or "").strip()
        metodo = (cfg.woo_sync_metodo_pago or "").strip()
        if canal and metodo:
            return canal, metodo
    except Exception:
        pass
    return (os.getenv("WOO_SYNC_CANAL") or "Web").strip(), (os.getenv("WOO_SYNC_METODO_PAGO") or "Tarjeta").strip()


def tarjeta_price_for_precio_lista(precio_lista: Decimal | str) -> Decimal:
    """
    Precio tarjeta = precio_lista * (1 + %/100) según EsquemaPrecioCanal.
    Canal/método: WOO_SYNC_CANAL (default Web), WOO_SYNC_METODO_PAGO (default Tarjeta).
    Usa el porcentaje efectivo (considera margen_objetivo + ajuste).
    """
    from ventas.models import CanalVenta, EsquemaPrecioCanal, MetodoPago

    canal_nombre, metodo_nombre = _woo_sync_canal_metodo()
    canal = CanalVenta.objects.filter(nombre__iexact=canal_nombre, is_deleted=False).first()
    if not canal:
        canal = CanalVenta.objects.filter(nombre__iexact="Web", is_deleted=False).first()
    if not canal:
        return Decimal(precio_lista).quantize(Decimal("0.01"))

    metodo = MetodoPago.objects.filter(nombre__iexact=metodo_nombre, activo=True).first()
    if not metodo:
        metodo = MetodoPago.objects.filter(nombre__icontains="Tarjeta", activo=True).first()
    
    esquema = None
    if metodo:
        esquema = EsquemaPrecioCanal.objects.filter(canal=canal, metodo_pago=metodo, is_deleted=False).first()
    if not esquema:
        esquema = EsquemaPrecioCanal.objects.filter(canal=canal, is_deleted=False).exclude(porcentaje=0).first()

    porcentaje = esquema.porcentaje_efectivo if esquema else Decimal("0")
    return (
        Decimal(precio_lista) * (Decimal("1") + (Decimal(porcentaje) / Decimal("100")))
    ).quantize(Decimal("0.01"))


def aggregate_tarjeta_items_by_product_id(
    modelos: Iterable[Any],
) -> tuple[list[dict], int, dict[int, set[str]]]:
    """
    Une por woocommerce_product_id (sin SKU): un precio tarjeta por producto Woo.
    Objetos esperados: .precio_lista, .woocommerce_product_id

    Returns:
        items para push_prices, cantidad omitidos sin ID, mapa product_id -> precios en conflicto.
    """
    by_product: dict[int, Decimal] = {}
    conflicts: dict[int, set[str]] = {}
    skipped = 0
    for m in modelos:
        if not getattr(m, "woocommerce_product_id", None):
            skipped += 1
            continue
        price = tarjeta_price_for_precio_lista(m.precio_lista)
        pid = int(m.woocommerce_product_id)
        if pid not in by_product:
            by_product[pid] = price
        elif by_product[pid] != price:
            conflicts.setdefault(pid, set()).add(str(by_product[pid]))
            conflicts[pid].add(str(price))

    items = [build_item(pid, None, price) for pid, price in by_product.items()]
    return items, skipped, conflicts


def run_tarjeta_push_for_queryset(
    modelos: Iterable[Any],
    *,
    dry_run: bool = False,
) -> tuple[dict, list[dict], int, dict[int, set[str]]]:
    """
    Calcula items, llama push_prices. Devuelve (respuesta api, items, skipped, conflicts).
    """
    items, skipped, conflicts = aggregate_tarjeta_items_by_product_id(modelos)
    if not items:
        return {}, items, skipped, conflicts
    cfg = WooPushConfig.from_db()
    res = push_prices(cfg, items, dry_run=dry_run)
    return res, items, skipped, conflicts

