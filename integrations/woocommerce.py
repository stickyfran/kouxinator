from __future__ import annotations

import json
import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import requests


@dataclass(frozen=True)
class WooConfig:
    base_url: str
    consumer_key: Optional[str] = None
    consumer_secret: Optional[str] = None
    username: Optional[str] = None
    app_password: Optional[str] = None
    timeout_s: int = 20

    @staticmethod
    def from_env() -> "WooConfig":
        base_url = (os.getenv("WOO_BASE_URL") or "").strip().rstrip("/")
        return WooConfig(
            base_url=base_url,
            consumer_key=(os.getenv("WOO_CONSUMER_KEY") or "").strip() or None,
            consumer_secret=(os.getenv("WOO_CONSUMER_SECRET") or "").strip() or None,
            username=(os.getenv("WOO_USERNAME") or "").strip() or None,
            app_password=(os.getenv("WOO_APP_PASSWORD") or "").strip() or None,
            timeout_s=int(os.getenv("WOO_TIMEOUT_S") or "20"),
        )

    @staticmethod
    def from_db() -> "WooConfig":
        """Lee configuración desde la DB (ConfiguracionIntegraciones)."""
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        base_url = (cfg.woo_base_url or "").strip().rstrip("/")
        consumer_key = (cfg.woo_consumer_key or "").strip() or None
        consumer_secret = (cfg.woo_consumer_secret or "").strip() or None
        username = (cfg.woo_username or "").strip() or None
        app_password = (cfg.woo_app_password or "").strip() or None
        if not base_url:
            # Fallback a env si no hay datos en DB
            return WooConfig.from_env()
        return WooConfig(
            base_url=base_url,
            consumer_key=consumer_key,
            consumer_secret=consumer_secret,
            username=username,
            app_password=app_password,
            timeout_s=cfg.woo_timeout_s or 20,
        )


class WooError(RuntimeError):
    pass


def _request_auth_kwargs(cfg: WooConfig, base_params: dict | None = None) -> dict:
    """
    Construye de forma exclusiva los argumentos para requests.
    Prioridad:
      1. Claves de API REST (consumer_key / consumer_secret) como query params.
      2. Si no hay claves, Basic Auth con username / app_password.
    NUNCA mezcla ambos métodos para evitar respuestas 401/403 de WooCommerce.
    """
    params = dict(base_params or {})
    kwargs: dict = {}
    if cfg.consumer_key and cfg.consumer_secret:
        params["consumer_key"] = cfg.consumer_key
        params["consumer_secret"] = cfg.consumer_secret
    elif cfg.username and cfg.app_password:
        kwargs["auth"] = (cfg.username, cfg.app_password)
    kwargs["params"] = params
    return kwargs



def _wc_url(cfg: WooConfig, path: str) -> str:
    if not cfg.base_url:
        raise WooError("Falta WOO_BASE_URL (ej: https://www.koux.com.ar)")
    return f"{cfg.base_url}/wp-json/wc/v3{path}"


def _safe_json(resp: requests.Response) -> dict | list:
    try:
        return resp.json()
    except Exception as orig_err:
        # Check if response text has valid JSON embedded after PHP warnings/notices
        text = resp.text or ""
        start_bracket = text.find('[')
        start_brace = text.find('{')

        start_idx = -1
        if start_bracket != -1 and start_brace != -1:
            start_idx = min(start_bracket, start_brace)
        elif start_bracket != -1:
            start_idx = start_bracket
        elif start_brace != -1:
            start_idx = start_brace

        if start_idx != -1:
            clean_text = text[start_idx:]
            try:
                return json.loads(clean_text)
            except Exception:
                pass

        body_preview = text.strip()[:300]
        raise WooError(
            f"Respuesta inválida de WooCommerce (HTTP {resp.status_code}, no es JSON): {body_preview or '(cuerpo vacío)'}"
        ) from orig_err


def find_product_by_sku(cfg: WooConfig, sku: str) -> Optional[dict]:
    """
    Busca un producto simple por SKU.
    Nota: Woo no devuelve variaciones en /products?sku= en todos los setups.
    Para variaciones, lo más robusto es mapear al product_id/variation_id.
    """
    sku = (sku or "").strip()
    if not sku:
        return None
    url = _wc_url(cfg, "/products")
    req_kwargs = _request_auth_kwargs(cfg, {"sku": sku})
    resp = requests.get(url, timeout=cfg.timeout_s, **req_kwargs)
    if resp.status_code != 200:
        raise WooError(f"Error buscando SKU {sku}: HTTP {resp.status_code} {resp.text[:200]}")
    data = _safe_json(resp)
    if not data:
        return None
    return data[0]


def update_product_regular_price(cfg: WooConfig, product_id: int, price: Decimal) -> dict:
    url = _wc_url(cfg, f"/products/{int(product_id)}")
    payload = {"regular_price": f"{Decimal(price):.2f}"}
    req_kwargs = _request_auth_kwargs(cfg)
    resp = requests.put(url, json=payload, timeout=cfg.timeout_s, **req_kwargs)
    if resp.status_code not in (200, 201):
        raise WooError(f"Error actualizando producto #{product_id}: HTTP {resp.status_code} {resp.text[:200]}")
    return _safe_json(resp)


def list_orders(
    cfg: WooConfig,
    *,
    page: int = 1,
    per_page: int = 20,
    status: Optional[str] = None,
    after: Optional[str] = None,
    before: Optional[str] = None,
    orderby: str = 'date',
    order: str = 'desc',
) -> tuple[list[dict], dict]:
    """
    Lista pedidos WooCommerce REST v3.
    Returns (orders_list, headers_dict) — headers incluyen X-WP-Total y X-WP-TotalPages si existen.

    status: any, pending, processing, on-hold, completed, cancelled, refunded, failed, trash
    after/before: ISO8601 (ej. 2026-05-01T00:00:00)
    """
    url = _wc_url(cfg, '/orders')
    params = {
        'page': max(1, int(page)),
        'per_page': min(100, max(1, int(per_page))),
        'orderby': orderby,
        'order': order,
    }
    if status:
        params['status'] = status
    if after:
        params['after'] = after
    if before:
        params['before'] = before
    req_kwargs = _request_auth_kwargs(cfg, params)
    resp = requests.get(url, timeout=cfg.timeout_s, **req_kwargs)
    if resp.status_code != 200:
        raise WooError(f"Error listando pedidos WooCommerce: HTTP {resp.status_code} {resp.text[:300]}")
    data = _safe_json(resp)
    if not isinstance(data, list):
        raise WooError('Respuesta de pedidos WooCommerce inválida.')
    hdr = {
        'X-WP-Total': resp.headers.get('X-WP-Total'),
        'X-WP-TotalPages': resp.headers.get('X-WP-TotalPages'),
    }
    return data, hdr


def get_order(cfg: WooConfig, order_id: int) -> dict:
    """Detalle de un pedido por ID."""
    url = _wc_url(cfg, f'/orders/{int(order_id)}')
    req_kwargs = _request_auth_kwargs(cfg)
    resp = requests.get(url, timeout=cfg.timeout_s, **req_kwargs)
    if resp.status_code != 200:
        raise WooError(f"Error obteniendo pedido #{order_id}: HTTP {resp.status_code} {resp.text[:200]}")
    return _safe_json(resp)


def update_order_status(cfg: WooConfig, order_id: int, status: str) -> dict:
    """Actualiza el estado de un pedido en WooCommerce (ej: 'completed', 'processing')."""
    url = _wc_url(cfg, f'/orders/{int(order_id)}')
    payload = {'status': status}
    req_kwargs = _request_auth_kwargs(cfg)
    resp = requests.put(url, json=payload, timeout=cfg.timeout_s, **req_kwargs)
    if resp.status_code not in (200, 201):
        raise WooError(f"Error actualizando pedido #{order_id} a '{status}': HTTP {resp.status_code} {resp.text[:200]}")
    return _safe_json(resp)


