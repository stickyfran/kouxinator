"""
integrations/views.py — Webhook endpoints for external integrations.

HMAC-based authentication for receiving stats from the WordPress
invoice automation module.
"""

import hashlib
import hmac
import json
import logging

from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone

from produccion.models import ConfiguracionIntegraciones

logger = logging.getLogger(__name__)


def _verify_hmac(request) -> bool:
    """
    Verify HMAC-SHA256 signature from WordPress.
    Same scheme as the price sync plugin.
    """
    api_key = request.META.get('HTTP_X_KOUX_APIKEY', '')
    timestamp = request.META.get('HTTP_X_KOUX_TIMESTAMP', '')
    signature = request.META.get('HTTP_X_KOUX_SIGNATURE', '')

    if not api_key or not timestamp or not signature:
        return False

    cfg = ConfiguracionIntegraciones.get_solo()

    # Try webhook-specific credentials first, fall back to push credentials
    expected_api_key = cfg.invoice_stats_api_key or cfg.woo_push_api_key or ''
    expected_secret = cfg.invoice_stats_api_secret or cfg.woo_push_api_secret or ''

    if not expected_api_key or not expected_secret:
        logger.warning('Invoice webhook: API credentials not configured.')
        return False

    # Constant-time compare API key
    if not hmac.compare_digest(api_key, expected_api_key):
        return False

    # Check timestamp skew (max 5 minutes)
    try:
        ts = int(timestamp)
        now = int(timezone.now().timestamp())
        if abs(now - ts) > 300:
            logger.warning('Invoice webhook: timestamp skew too large.')
            return False
    except ValueError:
        return False

    # Verify signature
    body = request.body.decode('utf-8')
    expected_sig = hmac.new(
        expected_secret.encode('utf-8'),
        f"{timestamp}\n{body}".encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(signature, expected_sig)


@csrf_exempt
@require_POST
def webhook_invoice_stats(request):
    """
    Receive monthly invoice statistics from WordPress.

    Expected payload:
    {
        "periodo": "2026-06",
        "generated_at": "2026-06-23 10:00:00",
        "costos_fijos": { "total": 12345.67, "detalle": [...] },
        "proximos_vencimientos": { "total_proyectado": 20000.00, "items": [...] },
        "variacion_precios_insumos": { "total_insumos_actualizados": 15, "detalle": [...] },
        "registro_kwh": [...]
    }
    """
    # Verify HMAC
    if not _verify_hmac(request):
        return JsonResponse(
            {'error': 'Autenticación HMAC fallida.'},
            status=401,
        )

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except json.JSONDecodeError:
        return JsonResponse(
            {'error': 'JSON inválido.'},
            status=400,
        )

    periodo = payload.get('periodo', '')
    if not periodo:
        return JsonResponse(
            {'error': 'Campo "periodo" requerido.'},
            status=400,
        )

    # Log the received stats
    logger.info(
        'Invoice stats received for periodo=%s: '
        'costos_fijos=%.2f, gasto_proyectado=%.2f, insumos_actualizados=%d',
        periodo,
        payload.get('costos_fijos', {}).get('total', 0),
        payload.get('proximos_vencimientos', {}).get('total_proyectado', 0),
        payload.get('variacion_precios_insumos', {}).get('total_insumos_actualizados', 0),
    )

    # TODO: Store stats in a Django model for historical tracking.
    # The WordPress plugin writes to koux_monthly_stats directly.
    # This endpoint can be extended to write to a Django model as well.

    return JsonResponse({
        'ok': True,
        'periodo': periodo,
        'message': 'Estadísticas recibidas correctamente.',
    })
