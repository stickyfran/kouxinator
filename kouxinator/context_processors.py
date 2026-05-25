"""Context processors del proyecto."""
import re
from django.core.cache import cache
from django.utils import timezone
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
    """Inyecta contadores y listas recientes para los badges del header (cacheado 30s)."""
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
            .order_by('-fecha_creacion')[:8]
        )
        ventas_procesando_list = [
            {
                'pk': p.pk,
                'nombre': str(p.cliente) if p.cliente else (p.nombre_comprador or f'Pedido #{p.pk}'),
                'estado': ESTADO_ENVIO_LABELS.get(p.estado_envio, 'En Producción'),
                'monto': str(p.monto_total),
                'canal': str(p.canal),
            }
            for p in ventas_procesando_qs
        ]
        ventas_procesando_count = Pedido.objects.filter(ventas_q).count()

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
            'badge_corte': UnidadFisica.objects.filter(estado_produccion='CORTE').count(),
            'badge_corte_items': corte_list,
            'badge_confeccion': UnidadFisica.objects.filter(estado_produccion='CONFECCION').count(),
            'badge_confeccion_items': confeccion_list,
        }
        cache.set('nav_badges', cached, 30)

    return cached


def branding_context(request):
    """Inyecta logo, favicon, nombre de la app y colores del sidebar en todos los templates (cacheado)."""
    data = cache.get('branding_config')
    if data is None:
        config = ConfiguracionSistema.get_solo()
        data = {
            'app_name': config.nombre_app or 'Kouxinator',
            'app_logo_url': config.logo.url if config.logo else '',
            'app_favicon_url': config.favicon.url if config.favicon else '',
            'sidebar_color_ventas': config.sidebar_color_ventas,
            'sidebar_color_modelos': config.sidebar_color_modelos,
            'sidebar_color_talleres': config.sidebar_color_talleres,
            'sidebar_color_depositos': config.sidebar_color_depositos,
            'sidebar_color_pedidos': config.sidebar_color_pedidos,
            'sidebar_color_fiscal': config.sidebar_color_fiscal,
            'sidebar_color_insumos': config.sidebar_color_insumos,
            'sidebar_color_reportes': config.sidebar_color_reportes,
            'sidebar_color_auditoria': config.sidebar_color_auditoria,
            'sidebar_color_ajustes': config.sidebar_color_ajustes,
        }
        cache.set('branding_config', data, 300)
    return data
