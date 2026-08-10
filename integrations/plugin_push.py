"""
integrations/plugin_push.py — Push WordPress plugin updates from Django.

Packages the local WordPress plugin files (from wp_plugins/koux-flexible-woocommerce-price-sync/)
into a ZIP, base64-encodes it, and sends it to the plugin's self-update REST endpoint
on the WordPress site.

Uses the same HMAC-SHA256 authentication scheme as the price sync and ML pull modules.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from zipfile import ZipFile, ZIP_DEFLATED

import requests

logger = logging.getLogger(__name__)

# ── Path to the local plugin source (relative to this Django project) ──
PLUGIN_SOURCE_DIR = Path(__file__).resolve().parent.parent / "wp_plugins" / "koux-flexible-link"


class PluginPushError(RuntimeError):
    pass


@dataclass(frozen=True)
class PluginPushConfig:
    """Configuration for pushing plugin updates to WordPress.

    Attributes:
        url: Full URL of the plugin-update endpoint on the WP site,
             e.g. "https://www.koux.com.ar/wp-json/koux-sync/v1/plugin-update"
        api_key: API key for HMAC auth (same as price sync).
        api_secret: API secret for HMAC auth (same as price sync).
        timeout_s: HTTP request timeout in seconds.
    """
    url: str
    api_key: str
    api_secret: str
    timeout_s: int = 60  # longer timeout for ZIP uploads

    @staticmethod
    def from_env() -> "PluginPushConfig":
        url = (os.getenv("PLUGIN_PUSH_URL") or "").strip()
        api_key = (os.getenv("PLUGIN_PUSH_API_KEY") or "").strip()
        api_secret = (os.getenv("PLUGIN_PUSH_API_SECRET") or "").strip()
        if not url:
            raise PluginPushError(
                "Falta PLUGIN_PUSH_URL. "
                "Ej: https://www.koux.com.ar/wp-json/koux-sync/v1/plugin-update"
            )
        if not api_key or not api_secret:
            raise PluginPushError(
                "Faltan PLUGIN_PUSH_API_KEY / PLUGIN_PUSH_API_SECRET. "
                "Usá las mismas credenciales generadas en el plugin WP "
                "(WooCommerce → Koux Flexible Sync → Sincronización de Precios)."
            )
        return PluginPushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("PLUGIN_PUSH_TIMEOUT_S") or "60"),
        )

    @staticmethod
    def from_db() -> "PluginPushConfig":
        """Lee configuración desde la DB (ConfiguracionIntegraciones).

        Uses the existing WooCommerce push credentials (woo_push_url, woo_push_api_key,
        woo_push_api_secret) and derives the plugin-update URL from the push URL.

        This avoids requiring new DB fields — the plugin reuses the same pair of
        API credentials already configured for price sync.
        """
        from produccion.models import ConfiguracionIntegraciones

        cfg = ConfiguracionIntegraciones.get_solo()

        # Derive from existing WooCommerce push credentials.
        # woo_push_url is like: https://www.koux.com.ar/wp-json/koux-sync/v1/prices
        # Derive plugin-update URL by replacing the last path segment.
        woo_url = (cfg.woo_push_url or "").strip()
        if woo_url:
            base = woo_url.rstrip("/")
            if base.endswith("/prices"):
                base = base.rsplit("/prices", 1)[0]
            url = base + "/plugin-update"
            api_key = cfg.woo_push_api_key or ""
            api_secret = cfg.woo_push_api_secret or ""
        else:
            url = ""
            api_key = ""
            api_secret = ""

        # If no DB config, fall back to environment variables
        if not url:
            url = (os.getenv("PLUGIN_PUSH_URL") or "").strip()
            api_key = (os.getenv("PLUGIN_PUSH_API_KEY") or "").strip()
            api_secret = (os.getenv("PLUGIN_PUSH_API_SECRET") or "").strip()

        if not url:
            raise PluginPushError(
                "No se encontró configuración para plugin push.\n\n"
                "Opción 1 (recomendada): Configurá WOO_PUSH_URL, WOO_PUSH_API_KEY y "
                "WOO_PUSH_API_SECRET en Admin → Producción → Configuración de Integraciones. "
                "El endpoint plugin-update se deriva automáticamente.\n\n"
                "Opción 2: Usá las variables de entorno PLUGIN_PUSH_URL, "
                "PLUGIN_PUSH_API_KEY, PLUGIN_PUSH_API_SECRET."
            )
        if not api_key or not api_secret:
            raise PluginPushError(
                "Faltan credenciales API para plugin push.\n\n"
                "Generalas en WooCommerce → Koux Flexible Sync → "
                "Sincronización de Precios, y copialas en la configuración "
                "de Django (DB o .env)."
            )

        return PluginPushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("PLUGIN_PUSH_TIMEOUT_S") or "60"),
        )


def _sign(ts: int, body: str, secret: str) -> str:
    """HMAC-SHA256 signature, same scheme as the price sync plugin."""
    msg = f"{ts}\n{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _iter_plugin_files(base_dir: Path) -> Iterator[tuple[Path, str]]:
    """Walk the plugin directory and yield (path, relative_path) pairs.

    Skips common development/storage artifacts.
    """
    skip_prefixes = {".", "__pycache__", "node_modules"}
    skip_suffixes = {".pyc", ".pyo", ".bak", ".swp"}

    for root, dirs, files in os.walk(base_dir):
        # Prune unwanted directories in-place
        dirs[:] = [d for d in dirs if d not in skip_prefixes]

        for fname in files:
            if any(fname.startswith(p) for p in skip_prefixes):
                continue
            if any(fname.endswith(s) for s in skip_suffixes):
                continue

            full_path = Path(root) / fname
            rel_path = full_path.relative_to(base_dir)
            yield full_path, str(rel_path)


PRONTERA_PLUGIN_SOURCE_DIR = Path(__file__).resolve().parent.parent / "wp_plugins" / "prontera-plugin"


def build_plugin_zip(
    base_dir: Path | None = None,
    folder_name: str = "koux-flexible-link",
    main_file_name: str = "koux-flexible-link.php",
) -> tuple[bytes, str]:
    """Create a ZIP of the plugin files in memory.

    Returns:
        (zip_bytes, detected_version)
    """
    if base_dir is None:
        base_dir = PLUGIN_SOURCE_DIR

    if not base_dir.is_dir():
        raise PluginPushError(
            f"No se encontró el directorio del plugin: {base_dir}. "
            "¿Estás ejecutando desde el proyecto Django correcto?"
        )

    buf = io.BytesIO()
    version = "unknown"

    with ZipFile(buf, "w", ZIP_DEFLATED) as zf:
        for full_path, rel_path in _iter_plugin_files(base_dir):
            # Write file into the ZIP with the plugin folder prefix
            zip_path = f"{folder_name}/{rel_path}"
            zf.write(str(full_path), zip_path)

            # Detect version from main plugin file
            if rel_path == main_file_name:
                content = full_path.read_text("utf-8", errors="replace")
                for line in content.splitlines():
                    line = line.strip()
                    if line.startswith("* Version:") or line.startswith(" * Version:"):
                        version = line.split(":", 1)[1].strip()
                        break

    zip_bytes = buf.getvalue()
    logger.info(
        "Plugin ZIP (%s) creado: %.1f KB, versión %s",
        folder_name,
        len(zip_bytes) / 1024,
        version,
    )
    return zip_bytes, version


def push_prontera_plugin_update(
    cfg: PluginPushConfig,
    *,
    dry_run: bool = False,
) -> dict:
    zip_bytes, version = build_plugin_zip(
        base_dir=PRONTERA_PLUGIN_SOURCE_DIR,
        folder_name="prontera-plugin",
        main_file_name="prontera-plugin.php",
    )
    zip_b64 = base64.b64encode(zip_bytes).decode("ascii")

    payload = {
        "plugin_zip_b64": zip_b64,
        "version": version,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    if dry_run:
        logger.info(
            "[DRY RUN] Enviar Prontera Plugin versión %s a %s (%.1f KB)",
            version,
            cfg.url,
            len(zip_bytes) / 1024,
        )
        return {
            "ok": True,
            "dry_run": True,
            "version": version,
            "size_kb": round(len(zip_bytes) / 1024, 1),
            "url": cfg.url,
        }

    ts = int(time.time())
    sig = _sign(ts, body, cfg.api_secret)

    logger.info("Enviando Prontera Plugin versión %s a %s ...", version, cfg.url)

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
        raise PluginPushError(
            f"WordPress respondió HTTP {resp.status_code}: {resp.text[:500]}"
        )

    try:
        result = resp.json()
    except Exception as exc:
        raise PluginPushError(
            f"WordPress devolvió JSON inválido: {resp.text[:300]}"
        ) from exc

    if not result.get("ok"):
        raise PluginPushError(
            f"WordPress rechazó la actualización: {result.get('message', 'sin mensaje')}"
        )

    logger.info(
        "Prontera Plugin actualizado correctamente → versión %s (backup: %s)",
        result.get("version", "?"),
        result.get("backup_path", "N/A"),
    )

    return result


def push_plugin_update(
    cfg: PluginPushConfig,
    *,
    dry_run: bool = False,
    base_dir: Path | None = None,
) -> dict:
    """Build the plugin ZIP and send it to the WordPress self-update endpoint.

    Args:
        cfg: Connection configuration for the WP plugin endpoint.
        dry_run: If True, only log what would be sent (no HTTP request).
        base_dir: Override the plugin source directory (for testing).

    Returns:
        dict with response from WordPress.

    Raises:
        PluginPushError: on network/auth/validation errors.
    """
    zip_bytes, version = build_plugin_zip(base_dir)
    zip_b64 = base64.b64encode(zip_bytes).decode("ascii")

    payload = {
        "plugin_zip_b64": zip_b64,
        "version": version,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    if dry_run:
        logger.info(
            "[DRY RUN] Enviar plugin versión %s a %s (%.1f KB)",
            version,
            cfg.url,
            len(zip_bytes) / 1024,
        )
        return {
            "ok": True,
            "dry_run": True,
            "version": version,
            "size_kb": round(len(zip_bytes) / 1024, 1),
            "url": cfg.url,
        }

    ts = int(time.time())
    sig = _sign(ts, body, cfg.api_secret)

    logger.info("Enviando plugin versión %s a %s ...", version, cfg.url)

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
        raise PluginPushError(
            f"WordPress respondió HTTP {resp.status_code}: {resp.text[:500]}"
        )

    try:
        result = resp.json()
    except Exception as exc:
        raise PluginPushError(
            f"WordPress devolvió JSON inválido: {resp.text[:300]}"
        ) from exc

    if not result.get("ok"):
        raise PluginPushError(
            f"WordPress rechazó la actualización: {result.get('message', 'sin mensaje')}"
        )

    logger.info(
        "Plugin actualizado correctamente → versión %s (backup: %s)",
        result.get("version", "?"),
        result.get("backup_path", "N/A"),
    )

    return result
