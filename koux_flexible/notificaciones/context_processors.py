"""Context processor para inyectar notificaciones no leídas en todas las páginas."""
from django.core.cache import cache
from django.db.models import Q

from .models import Notificacion


def notificaciones_context(request):
    if not request.user.is_authenticated:
        return {}
    cache_key = f"notif_unread_{request.user.pk}"
    recientes = cache.get(cache_key)
    if recientes is None:
        recientes = list(
            Notificacion.objects.filter(
                Q(usuario__isnull=True) | Q(usuario=request.user),
                leida=False,
            ).order_by('-fecha')[:6]
        )
        cache.set(cache_key, recientes, 60)
    count = len(recientes)
    return {
        'notificaciones_count': count,
        'notificaciones_recientes': recientes[:5],
    }
