"""
Push notification service using Web Push Protocol (VAPID).
Requires: pywebpush, py-vapid

Usage:
    from notificaciones.push_service import send_push_to_user

    send_push_to_user(user, "Título", "Mensaje", url="/notificaciones/")
"""
import json
import logging

from django.conf import settings

from .models import PushSubscription

logger = logging.getLogger('koux_flexible.push')


def send_push_to_user(user, title, body, url='/', tag=None, icon=None):
    """
    Envía una notificación push a todas las suscripciones activas de un usuario.
    Returns: cantidad de suscripciones a las que se envió exitosamente.
    """
    subs = PushSubscription.objects.filter(usuario=user, activo=True)
    if not subs.exists():
        return 0

    vapid_key = getattr(settings, 'WEBPUSH_VAPID_PRIVATE_KEY', '')
    if not vapid_key:
        logger.warning('VAPID private key not configured — push not sent')
        return 0

    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        logger.warning('pywebpush not installed — run: pip install pywebpush py-vapid')
        return 0

    payload = json.dumps({
        'title': title,
        'body': body,
        'url': url,
        'tag': tag or 'koux-flexible',
        'icon': icon or '/static/icons/icon-192.png',
        'badge': '/static/icons/icon-192.png',
    })

    vapid_claims = getattr(settings, 'WEBPUSH_VAPID_CLAIMS', {
        'sub': 'mailto:admin@koux_flexible.com'
    })

    sent = 0
    for sub in subs:
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth},
                },
                data=payload,
                vapid_private_key=vapid_key,
                vapid_claims=vapid_claims,
            )
            sent += 1
        except WebPushException as e:
            logger.warning(f'Push failed for {user}: {e}')
            if e.response and e.response.status_code in (404, 410):
                sub.activo = False
                sub.save(update_fields=['activo'])
        except Exception as e:
            logger.error(f'Unexpected push error for {user}: {e}')

    return sent


def send_push_global(title, body, url='/', tag=None):
    """Envía push a todos los usuarios con suscripciones activas."""
    from django.contrib.auth import get_user_model
    User = get_user_model()
    total = 0
    for user in User.objects.filter(push_subscriptions__activo=True).distinct():
        total += send_push_to_user(user, title, body, url, tag)
    return total


# ─── Signal: auto-send push when a Notificacion is created ──
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Notificacion


@receiver(post_save, sender=Notificacion)
def enviar_push_on_notificacion(sender, instance, created, **kwargs):
    if not created:
        return
    if instance.usuario:
        send_push_to_user(
            instance.usuario,
            title=instance.titulo,
            body=instance.mensaje,
            url=instance.enlace or '/notificaciones/',
            tag=instance.tipo,
        )
