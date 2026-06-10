"""Cliente API Mercado Libre (Argentina): OAuth y pedidos."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Optional

import requests
from django.utils import timezone


class MercadoLibreError(RuntimeError):
    pass


@dataclass(frozen=True)
class MercadoLibreConfig:
    app_id: str
    client_secret: str
    redirect_uri: str
    site_id: str = 'MLA'
    timeout_s: int = 25

    @staticmethod
    def from_env() -> 'MercadoLibreConfig':
        app_id = (os.getenv('ML_APP_ID') or '').strip()
        secret = (os.getenv('ML_CLIENT_SECRET') or '').strip()
        redirect = (os.getenv('ML_REDIRECT_URI') or '').strip()
        if not app_id or not secret or not redirect:
            raise MercadoLibreError(
                'Configurá ML_APP_ID, ML_CLIENT_SECRET y ML_REDIRECT_URI en el entorno.'
            )
        return MercadoLibreConfig(
            app_id=app_id,
            client_secret=secret,
            redirect_uri=redirect,
            site_id=(os.getenv('ML_SITE_ID') or 'MLA').strip(),
            timeout_s=int(os.getenv('ML_TIMEOUT_S') or '25'),
        )

    @staticmethod
    def from_db() -> 'MercadoLibreConfig':
        """Lee configuración desde la DB (ConfiguracionIntegraciones)."""
        from produccion.models import ConfiguracionIntegraciones
        cfg = ConfiguracionIntegraciones.get_solo()
        app_id = (cfg.ml_app_id or '').strip()
        secret = (cfg.ml_client_secret or '').strip()
        redirect = (cfg.ml_redirect_uri or '').strip()
        if not app_id or not secret or not redirect:
            # Fallback a env si no hay datos en DB
            return MercadoLibreConfig.from_env()
        return MercadoLibreConfig(
            app_id=app_id,
            client_secret=secret,
            redirect_uri=redirect,
            site_id=(cfg.ml_site_id or 'MLA').strip(),
            timeout_s=cfg.ml_timeout_s or 25,
        )


ML_AUTH_URL = 'https://auth.mercadolibre.com.ar/authorization'
ML_TOKEN_URL = 'https://api.mercadolibre.com/oauth/token'
ML_API = 'https://api.mercadolibre.com'


def authorization_url(cfg: MercadoLibreConfig, state: str) -> str:
    from urllib.parse import urlencode

    q = urlencode({
        'response_type': 'code',
        'client_id': cfg.app_id,
        'redirect_uri': cfg.redirect_uri,
        'state': state,
    })
    return f'{ML_AUTH_URL}?{q}'


def exchange_code_for_tokens(cfg: MercadoLibreConfig, code: str) -> dict:
    """Intercambia authorization_code por access_token + refresh_token."""
    data = {
        'grant_type': 'authorization_code',
        'client_id': cfg.app_id,
        'client_secret': cfg.client_secret,
        'code': code,
        'redirect_uri': cfg.redirect_uri,
    }
    resp = requests.post(ML_TOKEN_URL, data=data, timeout=cfg.timeout_s)
    if resp.status_code != 200:
        raise MercadoLibreError(f'Token ML HTTP {resp.status_code}: {resp.text[:400]}')
    return resp.json()


def refresh_access_token(cfg: MercadoLibreConfig, refresh_token: str) -> dict:
    data = {
        'grant_type': 'refresh_token',
        'client_id': cfg.app_id,
        'client_secret': cfg.client_secret,
        'refresh_token': refresh_token,
    }
    resp = requests.post(ML_TOKEN_URL, data=data, timeout=cfg.timeout_s)
    if resp.status_code != 200:
        raise MercadoLibreError(f'Refresh ML HTTP {resp.status_code}: {resp.text[:400]}')
    return resp.json()


def get_my_user(access_token: str, *, timeout_s: int = 25) -> dict:
    resp = requests.get(
        f'{ML_API}/users/me',
        headers={'Authorization': f'Bearer {access_token}'},
        timeout=timeout_s,
    )
    if resp.status_code != 200:
        raise MercadoLibreError(f'users/me HTTP {resp.status_code}')
    return resp.json()


def search_orders(
    access_token: str,
    seller_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
    timeout_s: int = 25,
) -> dict:
    """Busca pedidos del vendedor (estructura con paging + results)."""
    params = {
        'seller': seller_id,
        'offset': max(0, offset),
        'limit': min(50, max(1, limit)),
    }
    resp = requests.get(
        f'{ML_API}/orders/search',
        params=params,
        headers={'Authorization': f'Bearer {access_token}'},
        timeout=timeout_s,
    )
    if resp.status_code != 200:
        raise MercadoLibreError(f'orders/search HTTP {resp.status_code}: {resp.text[:400]}')
    return resp.json()


def get_order(access_token: str, order_id: str | int, *, timeout_s: int = 25) -> dict:
    resp = requests.get(
        f'{ML_API}/orders/{order_id}',
        headers={'Authorization': f'Bearer {access_token}'},
        timeout=timeout_s,
    )
    if resp.status_code != 200:
        raise MercadoLibreError(f'order/{order_id} HTTP {resp.status_code}')
    return resp.json()


def ensure_fresh_token(cfg: MercadoLibreConfig, token_row) -> str:
    """Si token_row (MercadoLibreToken) está vencido, refresca y persiste."""
    if not token_row.access_token:
        raise MercadoLibreError('No hay token de Mercado Libre. Autorizá la aplicación.')
    if token_row.expires_at and token_row.expires_at > timezone.now() + timedelta(seconds=60):
        return token_row.access_token
    if not token_row.refresh_token:
        raise MercadoLibreError('Token ML expirado y sin refresh. Volvé a autorizar.')
    data = refresh_access_token(cfg, token_row.refresh_token)
    token_row.access_token = data.get('access_token', '')
    token_row.refresh_token = data.get('refresh_token', token_row.refresh_token)
    sec = int(data.get('expires_in') or 0)
    token_row.expires_at = timezone.now() + timedelta(seconds=max(sec - 60, 300))
    token_row.save(update_fields=['access_token', 'refresh_token', 'expires_at', 'updated_at'])
    return token_row.access_token
