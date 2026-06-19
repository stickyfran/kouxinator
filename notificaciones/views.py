from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import Notificacion, ConfiguracionAlerta, PushSubscription
from .services import generar_alertas
from koux_flexible.roles import permiso_required


@login_required
def notificacion_list(request):
    qs = Notificacion.objects.filter(
        Q(usuario=request.user) | Q(usuario__isnull=True)
    )
    tipo = request.GET.get('tipo')
    if tipo:
        qs = qs.filter(tipo=tipo)
    leida = request.GET.get('leida')
    if leida == '0':
        qs = qs.filter(leida=False)
    elif leida == '1':
        qs = qs.filter(leida=True)

    paginator = Paginator(qs, 25)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'notificaciones/notificacion_list.html', {
        'notificaciones': page,
        'tipo_actual': tipo,
        'leida_actual': leida,
        'tipos': Notificacion.TIPOS,
    })


@login_required
def marcar_leida(request, pk):
    notif = get_object_or_404(Notificacion, pk=pk)
    notif.leida = True
    notif.save(update_fields=['leida'])
    cache.delete(f"notif_unread_{request.user.pk}")
    # AJAX: return JSON so the frontend can redirect via JS without server round-trip
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'enlace': notif.enlace or ''})
    if notif.enlace:
        return redirect(notif.enlace)
    return redirect('notificaciones:notificacion_list')


@login_required
def marcar_todas_leidas(request):
    if request.method == 'POST':
        Notificacion.objects.filter(
            Q(usuario=request.user) | Q(usuario__isnull=True),
            leida=False,
        ).update(leida=True)
        cache.delete(f"notif_unread_{request.user.pk}")
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': 'Todas las notificaciones marcadas como leídas.'})
        messages.success(request, 'Todas las notificaciones marcadas como leídas.')
    return redirect('notificaciones:notificacion_list')


@login_required
@permiso_required('notificaciones.generar')
def generar_alertas_view(request):
    """Genera alertas manualmente (también se puede llamar desde management command)."""
    if request.method == 'POST':
        count = generar_alertas()
        if count:
            messages.info(request, f'Se generaron {count} alertas nuevas.')
        else:
            messages.success(request, 'No se detectaron situaciones que requieran alerta.')
    return redirect('notificaciones:notificacion_list')


@login_required
@permiso_required('notificaciones.configurar')
def configuracion_alertas(request):
    config = ConfiguracionAlerta.load()
    if request.method == 'POST':
        try:
            config.stock_minimo_por_modelo = int(request.POST.get('stock_minimo', 3))
            config.dias_retraso_produccion = int(request.POST.get('dias_retraso', 7))
            config.save()
            messages.success(request, 'Configuración de alertas actualizada.')
        except (ValueError, TypeError):
            messages.error(request, 'Valores no válidos.')
        return redirect('notificaciones:configuracion_alertas')
    return render(request, 'notificaciones/configuracion.html', {'config': config})


# ─── Push Subscription Endpoints ────────────────────────────

@csrf_exempt
@login_required
def push_subscribe(request):
    """Guarda una suscripción push del navegador."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    if not data.get('endpoint'):
        return JsonResponse({'error': 'endpoint required'}, status=400)

    keys = data.get('keys', {})
    PushSubscription.objects.update_or_create(
        usuario=request.user,
        endpoint=data['endpoint'],
        defaults={
            'p256dh': keys.get('p256dh', ''),
            'auth': keys.get('auth', ''),
            'user_agent': request.META.get('HTTP_USER_AGENT', ''),
            'activo': True,
        }
    )
    return JsonResponse({'ok': True})


@csrf_exempt
@login_required
def push_unsubscribe(request):
    """Desactiva una suscripción push."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    if data.get('endpoint'):
        PushSubscription.objects.filter(
            usuario=request.user, endpoint=data['endpoint']
        ).update(activo=False)
    else:
        # Desactivar todas las suscripciones del usuario
        PushSubscription.objects.filter(usuario=request.user).update(activo=False)

    return JsonResponse({'ok': True})
