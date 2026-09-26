"""Context processors del proyecto."""
import re
from django.core.cache import cache
from django.utils import timezone
from koux_flexible.permisos import TODOS_LOS_PERMISOS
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
    
    # Cache talleres for 70 seconds — they rarely change
    # (staggered TTL: 70s vs 55s nav_badges vs 65s notificaciones avoids cache stampede)
    talleres = cache.get('talleres_menu')
    if talleres is None:
        talleres = list(Taller.objects.filter(is_deleted=False).order_by('nombre').values('pk', 'nombre', 'tipo'))
        cache.set('talleres_menu', talleres, 70)
    
    # Detectar taller activo por URL
    active_taller_id = None
    match = _TALLER_URL_RE.search(request.path)
    if match:
        active_taller_id = int(match.group(1))
    
    return {
        'talleres_menu': talleres,
        'active_taller_id': active_taller_id,
    }


def _unidad_label(u):
    """Devuelve la etiqueta más descriptiva posible para una UnidadFisica."""
    if u.modelo:
        return str(u.modelo)
    # Pedido personalizado: primero notas_medidas, luego descripcion del detalle
    if u.notas_medidas:
        return u.notas_medidas[:60]
    try:
        desc = u.detallededido.descripcion
        if desc:
            return desc[:60]
    except Exception:
        pass
    return f'Personalizada #{u.pk}'


def nav_badges_context(request):
    """Inyecta contadores y listas recientes para los badges del header (cacheado 55s, staggered vs 70s/65s)."""
    if not request.user.is_authenticated:
        return {}

    cached = cache.get('nav_badges')
    if cached is None:
        from django.db.models import Q
        from ventas.models import Pedido
        ESTADO_ENVIO_LABELS = {
            'ENVIAR': 'Empaquetar',
            'EN_CAMINO': 'En Camino',
            'ENTREGADO': 'Entregado',
            'DEVOLUCION': 'Devolución',
            'CAMBIO': 'Cambio',
            'ENVIO_KOUX': 'Envío hacia Koux',
            'RECIBIDO_KOUX': 'Recibido en Koux',
            'CAMBIO_ENVIAR': 'Enviar Cambio',
            'CAMBIO_EN_CAMINO': 'Cambio en Camino',
            'CAMBIO_ENTREGADO': 'Cambio Entregado',
        }
        procesando_states = list(ESTADO_ENVIO_LABELS.keys())
        procesando_states.remove('ENTREGADO')
        procesando_states.remove('CAMBIO_ENTREGADO')

        # "Procesando" para el header: estados de envío activos o estados logísticos intermedios,
        # pero excluir pedidos ya Finalizados/Cancelados (p. ej. devoluciones finalizadas).
        ventas_q = (
            Q(estado_envio__in=procesando_states)
            | Q(estado_logistico__nombre__in=['En Producción', 'Listo para Entregar'])
        ) & ~Q(estado_logistico__nombre__in=['Finalizado', 'Cancelado'])

        ventas_procesando_qs = list(
            Pedido.objects.filter(ventas_q)
            .select_related('cliente', 'canal')
            .prefetch_related('pagos')
            .order_by('-fecha_creacion')[:8]
        )
        ventas_procesando_list = [
            {
                'pk': p.pk,
                'nombre': str(p.cliente) if p.cliente else (p.nombre_comprador or f'Pedido #{p.pk}'),
                'estado': ESTADO_ENVIO_LABELS.get(p.estado_envio, 'En Producción'),
                'monto': str(p.monto_total),
                'canal': str(p.canal),
                'saldo_pendiente': float(p.saldo_pendiente),
            }
            for p in ventas_procesando_qs
        ]
        ventas_procesando_count = len(ventas_procesando_qs)

        corte_qs = list(
            UnidadFisica.objects.filter(estado_produccion='CORTE')
            .select_related('modelo', 'taller_corte', 'detallepedido')
            .order_by('-fecha_corte')[:8]
        )
        now = timezone.now()
        corte_list = [
            {
                'pk': u.pk,
                'modelo': _unidad_label(u),
                'taller': u.taller_corte.nombre if u.taller_corte else 'Sin taller',
                'fecha': u.fecha_corte,
                'dias': (now - u.fecha_corte).days if u.fecha_corte else 0,
            }
            for u in corte_qs
        ]

        confeccion_qs = list(
            UnidadFisica.objects.filter(estado_produccion='CONFECCION')
            .select_related('modelo', 'taller_confeccion', 'detallepedido')
            .order_by('-fecha_confeccion')[:8]
        )
        confeccion_list = [
            {
                'pk': u.pk,
                'modelo': _unidad_label(u),
                'taller': u.taller_confeccion.nombre if u.taller_confeccion else 'Sin taller',
                'fecha': u.fecha_confeccion,
                'dias': (now - u.fecha_confeccion).days if u.fecha_confeccion else 0,
            }
            for u in confeccion_qs
        ]

        cached = {
            'badge_ventas_procesando': ventas_procesando_count,
            'badge_ventas_procesando_items': ventas_procesando_list,
            'badge_corte': len(corte_qs),
            'badge_corte_items': corte_list,
            'badge_confeccion': len(confeccion_qs),
            'badge_confeccion_items': confeccion_list,
        }
        cache.set('nav_badges', cached, 55)

    return cached


def _hex_to_rgba(hex_color, alpha=0.20):
    """Convierte #RRGGBB a rgba(R,G,B,alpha)."""
    h = hex_color.lstrip('#')
    if len(h) != 6:
        return 'rgba(0,0,0,0.2)'
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f'rgba({r},{g},{b},{alpha})'

_COLOR_FIELDS = ('ventas','modelos','talleres','depositos','pedidos','fiscal',
                 'insumos','reportes','auditoria','ajustes')

def branding_context(request):
    """Inyecta logo, favicon, nombre de la app y colores del sidebar (cacheado 300s)."""
    data = cache.get('branding_config')
    if data is None:
        config = ConfiguracionSistema.get_solo()
        data = {
            'app_name': config.nombre_app or 'Koux Flexible',
            'app_logo_url': config.logo.url if config.logo else '',
            'app_favicon_url': config.favicon.url if config.favicon else '',
        }
        for field in _COLOR_FIELDS:
            hex_val = getattr(config, f'sidebar_color_{field}')
            data[f'sidebar_color_{field}'] = hex_val
            data[f'sidebar_color_{field}_rgba'] = _hex_to_rgba(hex_val)
        cache.set('branding_config', data, 300)
    return data


def vapid_context(request):
    """Expone la VAPID public key para el frontend de push notifications."""
    from django.conf import settings
    return {
        'vapid_public_key': settings.WEBPUSH_VAPID_PUBLIC_KEY,
    }


def chat_badges_context(request):
    """Inyecta el conteo de chats no leídos para el sidebar."""
    if not request.user.is_authenticated:
        return {}
    try:
        from chat_center.models import ConversacionChat
        count = ConversacionChat.objects.filter(no_leido=True).count()
        return {'chat_no_leidos_count': count}
    except Exception:
        return {'chat_no_leidos_count': 0}

