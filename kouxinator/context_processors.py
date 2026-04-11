"""Context processors del proyecto."""
import re
from django.core.cache import cache
from kouxinator.permisos import TODOS_LOS_PERMISOS
from produccion.models import Taller, ConfiguracionSistema, UnidadFisica

# Pre-compile regex used on every request
_TALLER_URL_RE = re.compile(r'/talleres/(\d+)/')


def user_role_context(request):
    """Inyecta el rol y permisos del usuario en el contexto de todos los templates."""
    if not request.user.is_authenticated:
        return {}

    user = request.user

    # Cache role/permisos on the request object to avoid repeated DB hits
    # within the same request cycle (e.g., multiple template renders)
    if hasattr(request, '_cached_role_context'):
        return request._cached_role_context

    if user.is_superuser:
        result = {
            'user_role': 'Admin',
            'user_permisos': set(TODOS_LOS_PERMISOS),
            'is_admin': True,
        }
        request._cached_role_context = result
        return result

    # Single DB access for perfil + rol (avoid N+1)
    try:
        perfil = user.perfil
        rol = perfil.rol
        role_name = rol.nombre if rol else 'Sin rol'
        permisos_raw = set(rol.permisos) if rol else set()
    except Exception:
        role_name = 'Sin rol'
        permisos_raw = set()

    if '__all__' in permisos_raw:
        permisos = set(TODOS_LOS_PERMISOS)
    else:
        permisos = permisos_raw

    result = {
        'user_role': role_name,
        'user_permisos': permisos,
        'is_admin': '__all__' in permisos_raw,
    }
    request._cached_role_context = result
    return result


def talleres_context(request):
    """Inyecta los talleres en el contexto de todos los templates."""
    if not request.user.is_authenticated:
        return {}
    
    # Cache talleres for 60 seconds — they rarely change
    talleres = cache.get('talleres_menu')
    if talleres is None:
        talleres = list(Taller.objects.filter(is_deleted=False).order_by('nombre').values('pk', 'nombre', 'tipo'))
        cache.set('talleres_menu', talleres, 60)
    
    # Detectar taller activo por URL
    active_taller_id = None
    match = _TALLER_URL_RE.search(request.path)
    if match:
        active_taller_id = int(match.group(1))
    
    return {
        'talleres_menu': talleres,
        'active_taller_id': active_taller_id,
    }


def nav_badges_context(request):
    """Inyecta contadores para los badges del sidebar (cacheado 30s)."""
    if not request.user.is_authenticated:
        return {}

    cached = cache.get('nav_badges')
    if cached is None:
        from django.db.models import Q
        from ventas.models import Pedido
        procesando_states = [
            'ENVIAR', 'EN_CAMINO', 'CAMBIO', 'DEVOLUCION',
            'ENVIO_KOUX', 'RECIBIDO_KOUX', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO',
        ]
        ventas_procesando = Pedido.objects.filter(
            Q(estado_envio__in=procesando_states) |
            Q(estado_logistico__nombre='En Producción')
        ).count()
        unidades_corte = UnidadFisica.objects.filter(estado_produccion='CORTE').count()
        unidades_confeccion = UnidadFisica.objects.filter(estado_produccion='CONFECCION').count()
        cached = {
            'badge_ventas_procesando': ventas_procesando,
            'badge_corte': unidades_corte,
            'badge_confeccion': unidades_confeccion,
        }
        cache.set('nav_badges', cached, 30)

    return cached


def branding_context(request):
    """Inyecta logo, favicon y nombre de la app en todos los templates (cacheado)."""
    data = cache.get('branding_config')
    if data is None:
        config = ConfiguracionSistema.get_solo()
        data = {
            'app_name': config.nombre_app or 'Kouxinator',
            'app_logo_url': config.logo.url if config.logo else '',
            'app_favicon_url': config.favicon.url if config.favicon else '',
        }
        cache.set('branding_config', data, 300)
    return data
