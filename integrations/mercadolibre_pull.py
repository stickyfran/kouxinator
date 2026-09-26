"""Cliente para hacer pull de órdenes de Mercado Libre desde el plugin de WordPress.

El plugin WP es el que mantiene la conexión OAuth con ML y sincroniza
las órdenes periódicamente. Django consulta (pull) las órdenes desde
los endpoints REST del plugin.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Optional

import requests

logger = logging.getLogger(__name__)


class MLPullError(RuntimeError):
    pass


@dataclass(frozen=True)
class MLPullConfig:
    base_url: str
    api_key: str
    api_secret: str
    timeout_s: int = 25

    @staticmethod
    def from_env() -> "MLPullConfig":
        base_url = (os.getenv("ML_PULL_URL") or "").strip().rstrip("/")
        api_key = (os.getenv("ML_PULL_API_KEY") or "").strip()
        api_secret = (os.getenv("ML_PULL_API_SECRET") or "").strip()
        if not base_url:
            raise MLPullError("Falta ML_PULL_URL (ej. https://www.koux.com.ar/wp-json/koux-sync/v1/ml)")
        if not api_key or not api_secret:
            raise MLPullError("Faltan ML_PULL_API_KEY / ML_PULL_API_SECRET (generadas en el plugin WP).")
        return MLPullConfig(
            base_url=base_url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("ML_PULL_TIMEOUT_S") or "25"),
        )

    @staticmethod
    def from_db() -> "MLPullConfig":
        """Lee configuración desde la DB (ConfiguracionIntegraciones)."""
        from produccion.models import ConfiguracionIntegraciones

        cfg = ConfiguracionIntegraciones.get_solo()
        base_url = (cfg.ml_pull_url or "").strip().rstrip("/")
        api_key = (cfg.ml_pull_api_key or "").strip()
        api_secret = (cfg.ml_pull_api_secret or "").strip()
        if not base_url:
            raise MLPullError(
                "Falta ML Pull URL en Configuración de Integraciones. "
                "Configurala en Admin → Producción → Configuración de Integraciones."
            )
        if not api_key or not api_secret:
            raise MLPullError(
                "Faltan ML Pull API Key / Secret en Configuración de Integraciones. "
                "Generá credenciales en el plugin WP (WooCommerce → Koux Flexible Sync) "
                "y copialas en Admin → Producción → Configuración de Integraciones."
            )
        return MLPullConfig(
            base_url=base_url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=cfg.ml_pull_timeout_s or 25,
        )


def _sign(ts: int, body: str, secret: str) -> str:
    msg = f"{ts}\n{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _headers(cfg: MLPullConfig, body: str = "") -> dict:
    ts = int(time.time())
    sig = _sign(ts, body, cfg.api_secret)
    return {
        "X-Koux-ApiKey": cfg.api_key,
        "X-Koux-Timestamp": str(ts),
        "X-Koux-Signature": sig,
    }


def _maybe_raise(resp: requests.Response, context: str = ""):
    if resp.status_code < 200 or resp.status_code >= 300:
        raise MLPullError(
            f"WP plugin respondió HTTP {resp.status_code}{f' ({context})' if context else ''}: {resp.text[:300]}"
        )


def _url(cfg: MLPullConfig, path: str) -> str:
    return f"{cfg.base_url}{path}"


def pull_orders(
    cfg: MLPullConfig,
    *,
    offset: int = 0,
    limit: int = 50,
) -> dict:
    """Obtiene lista de órdenes ML pendientes desde el plugin WP.

    Returns:
        dict con keys: ok, total, offset, limit, orders[]
    """
    resp = requests.get(
        _url(cfg, "/orders"),
        params={"offset": max(0, offset), "limit": min(100, max(1, limit))},
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "pull_orders")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en pull_orders.")


def pull_order_detail(cfg: MLPullConfig, ml_order_id: str) -> dict:
    """Obtiene detalle completo de una orden ML específica."""
    resp = requests.get(
        _url(cfg, f"/orders/{ml_order_id}"),
        params={"nocache": "1", "t": str(int(time.time()))},
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"pull_order_detail/{ml_order_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido en order/{ml_order_id}.")


def mark_processed(cfg: MLPullConfig, ml_order_id: str) -> bool:
    """Marca una orden como procesada en el plugin WP."""
    body = '{}'
    resp = requests.post(
        _url(cfg, f"/orders/{ml_order_id}/processed"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"mark_processed/{ml_order_id}")
    try:
        data = resp.json()
        return bool(data.get("ok"))
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido en mark_processed/{ml_order_id}.")


def trigger_sync(cfg: MLPullConfig) -> dict:
    """Dispara sincronización manual en el plugin WP."""
    body = '{}'
    resp = requests.post(
        _url(cfg, "/sync"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "trigger_sync")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en trigger_sync.")


def pull_claims(
    cfg: MLPullConfig,
    *,
    ml_order_id: str | None = None,
    limit: int = 50,
) -> dict:
    """Obtiene claims no procesados desde el plugin WP.

    Args:
        ml_order_id: Filtrar por orden específica (opcional).

    Returns:
        dict con keys: ok, total, offset, limit, claims[]
    """
    params = {"limit": min(100, max(1, limit))}
    if ml_order_id:
        params["ml_order_id"] = ml_order_id
    resp = requests.get(
        _url(cfg, "/claims"),
        params=params,
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "pull_claims")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en claims.")


def mark_claim_processed(cfg: MLPullConfig, ml_claim_id: str) -> bool:
    """Marca un claim como procesado en el plugin WP."""
    body = '{}'
    resp = requests.post(
        _url(cfg, f"/claims/{ml_claim_id}/processed"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"mark_claim_processed/{ml_claim_id}")
    try:
        data = resp.json()
        return bool(data.get("ok"))
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido en mark_claim_processed/{ml_claim_id}.")


def oauth_status(cfg: MLPullConfig) -> dict:
    """Obtiene estado de la conexión OAuth con ML desde el plugin WP."""
    resp = requests.get(
        _url(cfg, "/oauth/status"),
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "oauth_status")
    return resp.json()


def pull_status_updates(
    cfg: MLPullConfig,
    *,
    since: str | None = None,
    limit: int = 50,
) -> dict:
    """Obtiene cambios de status de órdenes ML desde el plugin WP.

    Args:
        since: ISO datetime string (ej: '2026-06-18 00:00:00').
               Si None, devuelve todas las órdenes con cambios.

    Returns:
        dict con keys: ok, total, since, limit, updates[]
    """
    params = {"limit": min(100, max(1, limit))}
    if since:
        params["since"] = since
    resp = requests.get(
        _url(cfg, "/orders/status-updates"),
        params=params,
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "pull_status_updates")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en status-updates.")


def update_shipment_tracking(
    cfg: MLPullConfig,
    shipment_id: str,
    tracking_number: str,
    carrier: str = "correo_argentino",
) -> dict:
    """Actualiza el tracking number de un envío en Mercado Libre via WP plugin.

    Args:
        cfg: Configuración de conexión al plugin WP.
        shipment_id: ID del shipment en Mercado Libre.
        tracking_number: Número de seguimiento.
        carrier: Transportista (default: correo_argentino).

    Returns:
        dict con la respuesta de ML.
    """
    body = json.dumps({
        "tracking_number": tracking_number,
        "carrier": carrier,
    })
    resp = requests.post(
        _url(cfg, f"/shipments/{shipment_id}/tracking"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"update_shipment_tracking/{shipment_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido en shipment/{shipment_id}/tracking.")


def reply_order_message(
    cfg: MLPullConfig,
    ml_order_id: str,
    message_text: str,
) -> dict:
    """Envía un mensaje post-venta para una orden de Mercado Libre via WP plugin.

    Returns:
        dict con la respuesta de ML.
    """
    body = json.dumps({
        "ml_order_id": ml_order_id,
        "message_text": message_text,
    })
    resp = requests.post(
        _url(cfg, "/messages/reply"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"reply_order_message/{ml_order_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al responder mensaje de orden {ml_order_id}.")


def pull_unanswered_questions(cfg: MLPullConfig) -> dict:
    """Trae las preguntas pendientes de respuesta de Mercado Libre via WP plugin.

    Returns:
        dict con keys: questions[]
    """
    resp = requests.get(
        _url(cfg, "/questions/pending"),
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "pull_unanswered_questions")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido al consultar preguntas pendientes.")


def reply_question(
    cfg: MLPullConfig,
    question_id: str,
    text: str,
) -> dict:
    """Envía una respuesta a una pregunta pre-venta de Mercado Libre via WP plugin.

    Returns:
        dict con la respuesta de ML.
    """
    body = json.dumps({
        "question_id": question_id,
        "text": text,
    })
    resp = requests.post(
        _url(cfg, "/questions/reply"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"reply_question/{question_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al responder la pregunta {question_id}.")


def pull_messages(cfg: MLPullConfig, limit: int = 50) -> dict:
    """Obtiene mensajes no procesados desde el plugin WP.

    Returns:
        dict con keys: messages[]
    """
    params = {"limit": min(100, max(1, limit))}
    resp = requests.get(
        _url(cfg, "/messages"),
        params=params,
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "pull_messages")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en messages.")


def mark_message_processed(cfg: MLPullConfig, ml_message_id: str) -> bool:
    """Marca un mensaje como procesado en el plugin WP."""
    body = '{}'
    resp = requests.post(
        _url(cfg, f"/messages/{ml_message_id}/processed"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"mark_message_processed/{ml_message_id}")
    try:
        data = resp.json()
        return bool(data.get("ok"))
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido en mark_message_processed/{ml_message_id}.")


def pull_shipment_label(cfg: MLPullConfig, shipment_id: str) -> dict:
    """Descarga la etiqueta de envío de Mercado Libre via el plugin WP.

    Returns:
        dict con keys: ok, content_type, filename, base64_data
    """
    resp = requests.get(
        _url(cfg, f"/shipments/{shipment_id}/label"),
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"pull_shipment_label/{shipment_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al obtener la etiqueta del envío {shipment_id}.")


def parse_ml_label_error(err: Exception | str) -> str:
    """Extrae un mensaje legible y amigable a partir de un error devuelto por ML/WP."""
    err_str = str(err)
    if "status is delivered" in err_str:
        return "El envío ya figura como entregado en Mercado Libre y su etiqueta no está disponible para impresión."
    if "NOT_PRINTABLE" in err_str:
        return "Mercado Libre indica que este envío no se encuentra en estado disponible para imprimir etiquetas."
    try:
        import re
        m = re.search(r'\{.*\}', err_str)
        if m:
            d = json.loads(m.group(0))
            if "message" in d and isinstance(d["message"], str) and "{" in d["message"]:
                in_m = re.search(r'\{.*\}', d["message"])
                if in_m:
                    in_d = json.loads(in_m.group(0))
                    failed = in_d.get("failed_shipments", [])
                    if failed and "message" in failed[0]:
                        return f"Mercado Libre: {failed[0]['message']}"
            elif "message" in d and isinstance(d["message"], str):
                return f"Mercado Libre: {d['message']}"
    except Exception:
        pass
    return err_str


def fetch_and_process_shipment_label(cfg: MLPullConfig, shipment_id: str | int) -> tuple[bytes, str, str]:
    """Descarga la etiqueta de Mercado Libre consumiendo el plugin WP,
    y recorta el PDF para adaptarlo a impresoras térmicas (100x150mm) si es A4.

    Returns:
        (pdf_bytes, filename, content_type)
    """
    import base64
    import io

    try:
        from pypdf import PdfReader, PdfWriter
        has_pypdf = True
    except ImportError:
        has_pypdf = False

    label_res = pull_shipment_label(cfg, str(shipment_id))
    if not label_res.get("ok"):
        raise MLPullError("Error al descargar etiqueta: " + str(label_res.get("error", "")))

    b64 = label_res.get("base64_data")
    if not b64:
        raise MLPullError("La etiqueta vino vacía desde WP.")

    pdf_bytes = base64.b64decode(b64)
    content_type = label_res.get("content_type", "application/pdf")

    # Si es PDF, recortar para formato térmico (100x150mm)
    if has_pypdf and content_type == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            writer = PdfWriter()

            for page in reader.pages:
                box = page.mediabox
                width = float(box.upper_right[0]) - float(box.lower_left[0])
                height = float(box.upper_right[1]) - float(box.lower_left[1])

                # Si es A4 (> 350x500)
                if width > 350 and height > 500:
                    target_w = 283.4646  # 100 mm
                    target_h = 425.1969  # 150 mm

                    # Intentar detectar el recuadro exterior de la etiqueta en los comandos de dibujo
                    label_box = None
                    try:
                        contents = page.get_contents()
                        if contents:
                            for operands, operator in contents.operations:
                                op_name = operator.decode('latin1') if isinstance(operator, bytes) else str(operator)
                                if op_name == 're':
                                    rx, ry, rw, rh = [float(v) for v in operands]
                                    # La etiqueta ML típica mide aprox 90x148mm (255x420 pt)
                                    if 230 < rw < 320 and 380 < rh < 480:
                                        label_box = (rx, ry, rw, rh)
                                        break
                    except Exception:
                        pass

                    if label_box:
                        lx, ly, lw, lh = label_box
                        center_x = lx + lw / 2.0
                        center_y = ly + lh / 2.0
                    else:
                        # Coordenadas estándar de la etiqueta ML en hoja A4:
                        # inicia a ~11.1 mm (31.2 pt) y 51.4 mm (145.4 pt), con tamaño 90x148.5 mm
                        center_x = 31.18 + 255.69 / 2.0
                        center_y = 145.42 + 421.51 / 2.0

                    crop_x0 = center_x - target_w / 2.0
                    crop_x1 = center_x + target_w / 2.0
                    crop_y0 = center_y - target_h / 2.0
                    crop_y1 = center_y + target_h / 2.0

                    page.cropbox.lower_left = (crop_x0, crop_y0)
                    page.cropbox.upper_right = (crop_x1, crop_y1)
                    page.mediabox.lower_left = (crop_x0, crop_y0)
                    page.mediabox.upper_right = (crop_x1, crop_y1)

                    page.rotate(90)

                writer.add_page(page)

            out = io.BytesIO()
            writer.write(out)
            pdf_bytes = out.getvalue()
        except Exception as e:
            logger.warning(f"Error al recortar PDF de etiqueta ML {shipment_id}: {e}")

    filename = label_res.get("filename", f"etiqueta_ml_{shipment_id}.pdf")
    return pdf_bytes, filename, content_type


# ─────────────────────────────────────────────────────────────
# PUBLICACIONES / ITEMS (Mercado Libre CRUD & Bulk Price Push)
# ─────────────────────────────────────────────────────────────

def list_items(
    cfg: MLPullConfig,
    *,
    offset: int = 0,
    limit: int = 50,
    status: str | None = None,
    query: str | None = None,
) -> dict:
    """Obtiene la lista de publicaciones del vendedor desde Mercado Libre via WP plugin."""
    params = {"offset": max(0, offset), "limit": min(100, max(1, limit))}
    if status:
        params["status"] = status
    if query:
        params["q"] = query

    resp = requests.get(
        _url(cfg, "/items"),
        params=params,
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "list_items")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en list_items.")


def get_item_detail(cfg: MLPullConfig, ml_item_id: str) -> dict:
    """Obtiene detalle completo de una publicación (con descripción) via WP plugin."""
    resp = requests.get(
        _url(cfg, f"/items/{ml_item_id}"),
        headers=_headers(cfg),
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"get_item_detail/{ml_item_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al consultar ítem {ml_item_id}.")


def update_item(cfg: MLPullConfig, ml_item_id: str, data: dict) -> dict:
    """Actualiza campos de una publicación en ML (title, price, available_quantity, status, etc.) via WP plugin."""
    body = json.dumps(data, ensure_ascii=False)
    resp = requests.put(
        _url(cfg, f"/items/{ml_item_id}"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"update_item/{ml_item_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al actualizar ítem {ml_item_id}.")


def update_item_description(cfg: MLPullConfig, ml_item_id: str, description: str) -> dict:
    """Actualiza la descripción de una publicación en ML via WP plugin."""
    body = json.dumps({"description": description}, ensure_ascii=False)
    resp = requests.put(
        _url(cfg, f"/items/{ml_item_id}/description"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"update_item_description/{ml_item_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al actualizar descripción de ítem {ml_item_id}.")


def update_item_pictures(cfg: MLPullConfig, ml_item_id: str, pictures: list[dict]) -> dict:
    """Actualiza la lista de imágenes de una publicación en ML via WP plugin."""
    body = json.dumps({"pictures": pictures}, ensure_ascii=False)
    resp = requests.put(
        _url(cfg, f"/items/{ml_item_id}/pictures"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, f"update_item_pictures/{ml_item_id}")
    try:
        return resp.json()
    except Exception:
        raise MLPullError(f"WP plugin devolvió JSON inválido al actualizar fotos de ítem {ml_item_id}.")


def bulk_update_prices(cfg: MLPullConfig, items: list[dict], dry_run: bool = False) -> dict:
    """Envío masivo de actualización de precios a Mercado Libre via WP plugin.

    items: [{"ml_item_id": "MLA123...", "price": 16666.67}, ...]
    """
    payload = {"items": items, "dry_run": bool(dry_run)}
    body = json.dumps(payload, ensure_ascii=False)
    resp = requests.post(
        _url(cfg, "/items/bulk-update-prices"),
        data=body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **_headers(cfg, body),
        },
        timeout=cfg.timeout_s,
    )
    _maybe_raise(resp, "bulk_update_prices")
    try:
        return resp.json()
    except Exception:
        raise MLPullError("WP plugin devolvió JSON inválido en bulk_update_prices.")

