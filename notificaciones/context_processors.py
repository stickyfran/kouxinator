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
        # Staggered TTL (65s vs 55s nav_badges vs 70s talleres_menu — evita cache stampede)
        cache.set(cache_key, recientes, 65)
    count = len(recientes)
    return {
        'notificaciones_count': count,
        'notificaciones_recientes': recientes[:5],
    }
