from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.core.paginator import Paginator
from django.core.cache import cache
from django.http import HttpResponse
import csv
from .models import RegistroAuditoria
from koux_flexible.roles import permiso_required


@login_required
@permiso_required('auditoria.ver')
def auditoria_list(request):
    registros = RegistroAuditoria.objects.select_related('usuario')

    # Filtros
    accion = request.GET.get('accion')
    if accion:
        registros = registros.filter(accion=accion)

    modelo = request.GET.get('modelo')
    if modelo:
        registros = registros.filter(modelo=modelo)

    usuario = request.GET.get('usuario')
    if usuario:
        registros = registros.filter(usuario__username=usuario)

    q = request.GET.get('q', '').strip()
    if q:
        registros = registros.filter(
            Q(objeto_repr__icontains=q) | Q(modelo__icontains=q) | Q(usuario__username__icontains=q)
        )

    paginator = Paginator(registros, 30)
    page = paginator.get_page(request.GET.get('page'))

    # Valores únicos para filtros dropdown (cached 60s — grow slowly)
    modelos_unicos = cache.get('audit_modelos_unicos')
    if modelos_unicos is None:
        modelos_unicos = list(
            RegistroAuditoria.objects.values_list('modelo', flat=True)
            .distinct().order_by('modelo')
        )
        cache.set('audit_modelos_unicos', modelos_unicos, 60)

    usuarios_unicos = cache.get('audit_usuarios_unicos')
    if usuarios_unicos is None:
        usuarios_unicos = list(
            RegistroAuditoria.objects.exclude(usuario=None)
            .values_list('usuario__username', flat=True)
            .distinct().order_by('usuario__username')
        )
        cache.set('audit_usuarios_unicos', usuarios_unicos, 60)

    return render(request, 'auditoria/auditoria_list.html', {
        'registros': page,
        'q': q,
        'accion_actual': accion or '',
        'modelo_actual': modelo or '',
        'usuario_actual': usuario or '',
        'modelos_unicos': modelos_unicos,
        'usuarios_unicos': usuarios_unicos,
    })


@login_required
@permiso_required('auditoria.ver')
def auditoria_detail(request, pk):
    registro = get_object_or_404(RegistroAuditoria.objects.select_related('usuario'), pk=pk)
    contexto = registro.contexto
    relacionados = registro.registros_relacionados()
    return render(request, 'auditoria/auditoria_detail.html', {
        'registro': registro,
        'contexto': contexto,
        'relacionados': relacionados,
    })


@login_required
@permiso_required('auditoria.exportar')
def auditoria_export(request):
    registros = RegistroAuditoria.objects.select_related('usuario')
    # Propagate same filters as list view
    accion = request.GET.get('accion')
    if accion:
        registros = registros.filter(accion=accion)
    modelo = request.GET.get('modelo')
    if modelo:
        registros = registros.filter(modelo=modelo)
    usuario = request.GET.get('usuario')
    if usuario:
        registros = registros.filter(usuario__username=usuario)
    q = request.GET.get('q', '').strip()
    if q:
        registros = registros.filter(
            Q(objeto_repr__icontains=q) | Q(modelo__icontains=q) | Q(usuario__username__icontains=q)
        )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="auditoria.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Fecha', 'Usuario', 'Acción', 'Modelo', 'Objeto', 'IP', 'Cambios'])
    for r in registros.iterator():
        writer.writerow([
            r.fecha.strftime('%d/%m/%Y %H:%M:%S'),
            r.usuario.username if r.usuario else '—',
            r.get_accion_display(),
            r.modelo,
            r.objeto_repr,
            r.ip or '—',
            str(r.cambios) if r.cambios else '',
        ])
    return response
