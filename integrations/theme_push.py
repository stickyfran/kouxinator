"""
integrations/theme_push.py — Push WordPress Prontera theme updates from Django.

Packages the local WordPress theme files (from wp_themes/prontera-theme/)
into a ZIP, base64-encodes it, and sends it to the theme-update REST endpoint
on the WordPress site.

Uses the same HMAC-SHA256 authentication scheme as the price sync module.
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

# ── Path to the local theme source (relative to this Django project) ──
THEME_SOURCE_DIR = Path(__file__).resolve().parent.parent / "wp_plugins" / "prontera-theme"


class ThemePushError(RuntimeError):
    pass


@dataclass(frozen=True)
class ThemePushConfig:
    """Configuration for pushing theme updates to WordPress.

    Attributes:
        url: Full URL of the theme-update endpoint on the WP site,
             e.g. "https://www.koux.com.ar/wp-json/koux-sync/v1/theme-update"
        api_key: API key for HMAC auth (same as price sync).
        api_secret: API secret for HMAC auth (same as price sync).
        timeout_s: HTTP request timeout in seconds.
    """
    url: str
    api_key: str
    api_secret: str
    timeout_s: int = 60  # longer timeout for ZIP uploads

    @staticmethod
    def from_env() -> "ThemePushConfig":
        url = (os.getenv("THEME_PUSH_URL") or "").strip()
        api_key = (os.getenv("THEME_PUSH_API_KEY") or "").strip()
        api_secret = (os.getenv("THEME_PUSH_API_SECRET") or "").strip()
        if not url:
            raise ThemePushError(
                "Falta THEME_PUSH_URL. "
                "Ej: https://www.koux.com.ar/wp-json/koux-sync/v1/theme-update"
            )
        if not api_key or not api_secret:
            raise ThemePushError(
                "Faltan THEME_PUSH_API_KEY / THEME_PUSH_API_SECRET. "
                "Usá las mismas credenciales generadas en el plugin WP."
            )
        return ThemePushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("THEME_PUSH_TIMEOUT_S") or "60"),
        )

    @staticmethod
    def from_db() -> "ThemePushConfig":
        """Lee configuración desde la DB (ConfiguracionIntegraciones).

        Uses the existing WooCommerce push credentials (woo_push_url, woo_push_api_key,
        woo_push_api_secret) and derives the theme-update URL from the push URL.
        """
        from produccion.models import ConfiguracionIntegraciones

        cfg = ConfiguracionIntegraciones.get_solo()

        woo_url = (cfg.woo_push_url or "").strip()
        if woo_url:
            base = woo_url.rstrip("/")
            if base.endswith("/prices"):
                base = base.rsplit("/prices", 1)[0]
            url = base + "/theme-update"
            api_key = cfg.woo_push_api_key or ""
            api_secret = cfg.woo_push_api_secret or ""
        else:
            url = ""
            api_key = ""
            api_secret = ""

        # If no DB config, fall back to environment variables
        if not url:
            url = (os.getenv("THEME_PUSH_URL") or "").strip()
            api_key = (os.getenv("THEME_PUSH_API_KEY") or "").strip()
            api_secret = (os.getenv("THEME_PUSH_API_SECRET") or "").strip()

        if not url:
            raise ThemePushError(
                "No se encontró configuración para theme push.\n\n"
                "Configurá WOO_PUSH_URL, WOO_PUSH_API_KEY y WOO_PUSH_API_SECRET "
                "en Admin → Producción → Configuración de Integraciones."
            )
        if not api_key or not api_secret:
            raise ThemePushError(
                "Faltan credenciales API para theme push. "
                "Generalas en WooCommerce → Koux Flexible Sync."
            )

        return ThemePushConfig(
            url=url,
            api_key=api_key,
            api_secret=api_secret,
            timeout_s=int(os.getenv("THEME_PUSH_TIMEOUT_S") or "60"),
        )


def _sign(ts: int, body: str, secret: str) -> str:
    """HMAC-SHA256 signature, same scheme as price sync / plugin push."""
    msg = f"{ts}\n{body}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _iter_theme_files(base_dir: Path) -> Iterator[tuple[Path, str]]:
    """Walk the theme directory and yield (path, relative_path) pairs."""
    skip_prefixes = {".", "__pycache__", "node_modules"}
    skip_suffixes = {".pyc", ".pyo", ".bak", ".swp"}

    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in skip_prefixes]

        for fname in files:
            if any(fname.startswith(p) for p in skip_prefixes):
                continue
            if any(fname.endswith(s) for s in skip_suffixes):
                continue

            full_path = Path(root) / fname
            rel_path = full_path.relative_to(base_dir)
            yield full_path, str(rel_path)


def build_theme_zip(base_dir: Path | None = None) -> tuple[bytes, str]:
    """Create a ZIP of the theme files in memory.

    Returns:
        (zip_bytes, detected_version)
    """
    if base_dir is None:
        base_dir = THEME_SOURCE_DIR

    if not base_dir.is_dir():
        raise ThemePushError(
            f"No se encontró el directorio del tema: {base_dir}."
        )

    buf = io.BytesIO()
    version = "unknown"

    with ZipFile(buf, "w", ZIP_DEFLATED) as zf:
        for full_path, rel_path in _iter_theme_files(base_dir):
            zip_path = f"prontera-theme/{rel_path}"
            zf.write(str(full_path), zip_path)

            if rel_path == "style.css":
                content = full_path.read_text("utf-8", errors="replace")
                for line in content.splitlines():
                    line = line.strip()
                    if line.startswith("Version:") or line.startswith(" * Version:"):
                        version = line.split(":", 1)[1].strip()
                        break

    zip_bytes = buf.getvalue()
    logger.info(
        "Tema ZIP creado: %.1f KB, versión %s",
        len(zip_bytes) / 1024,
        version,
    )
    return zip_bytes, version


def push_theme_update(
    cfg: ThemePushConfig,
    *,
    dry_run: bool = False,
    base_dir: Path | None = None,
) -> dict:
    """Build the theme ZIP and send it to the WordPress self-update endpoint."""
    zip_bytes, version = build_theme_zip(base_dir)
    zip_b64 = base64.b64encode(zip_bytes).decode("ascii")

    payload = {
        "theme_zip_b64": zip_b64,
        "version": version,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    if dry_run:
        logger.info(
            "[DRY RUN] Enviar tema versión %s a %s (%.1f KB)",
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

    logger.info("Enviando tema Prontera versión %s a %s ...", version, cfg.url)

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
        raise ThemePushError(
            f"WordPress respondió HTTP {resp.status_code}: {resp.text[:500]}"
        )

    try:
        result = resp.json()
    except Exception as exc:
        raise ThemePushError(
            f"WordPress devolvió JSON inválido: {resp.text[:300]}"
        ) from exc

    if not result.get("ok"):
        raise ThemePushError(
            f"WordPress rechazó la actualización del tema: {result.get('message', 'sin mensaje')}"
        )

    logger.info(
        "Tema actualizado correctamente → versión %s (backup: %s)",
        result.get("version", "?"),
        result.get("backup_path", "N/A"),
    )

    return result
