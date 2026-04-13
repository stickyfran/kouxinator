"""Vistas de gestión de usuarios y roles (solo Admin)."""
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.http import JsonResponse

from .roles import permiso_required, get_user_role
from .forms import UserCreateForm, UserEditForm
from .permisos import PERMISOS_DISPONIBLES, TODOS_LOS_PERMISOS
from usuarios.models import Rol, PerfilUsuario


# ════════════════════════════════════════════════════════════════
# USUARIOS CRUD
# ════════════════════════════════════════════════════════════════

@login_required
@permiso_required('usuarios.ver')
def user_list(request):
    """Lista de usuarios con búsqueda."""
    users = User.objects.select_related('perfil__rol').order_by('-date_joined')
    q = request.GET.get('q', '').strip()
    if q:
        users = users.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q)
            | Q(last_name__icontains=q) | Q(email__icontains=q)
        )
    rol_filter = request.GET.get('rol', '').strip()
    if rol_filter:
        if rol_filter == 'sin_rol':
            users = users.filter(perfil__rol__isnull=True, is_superuser=False)
        else:
            users = users.filter(perfil__rol__nombre=rol_filter)

    paginator = Paginator(users, 20)
    page = paginator.get_page(request.GET.get('page'))

    # Enriquecer con rol calculado
    for u in page:
        u.rol_display = get_user_role(u)
        try:
            u.perfil_rol = u.perfil.rol
        except Exception:
            u.perfil_rol = None

    roles = Rol.objects.all()
    return render(request, 'usuarios/user_list.html', {
        'usuarios': page,
        'q': q,
        'rol_filter': rol_filter,
        'roles': roles,
    })


@login_required
@permiso_required('usuarios.crear')
def user_create(request):
    """Crear un usuario nuevo."""
    form = UserCreateForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        user = form.save()
        messages.success(request, f'Usuario «{user.username}» creado correctamente.')
        return redirect('usuarios:user_list')
    return render(request, 'usuarios/user_form.html', {
        'form': form,
        'titulo': 'Nuevo Usuario',
    })


@login_required
@permiso_required('usuarios.editar')
def user_edit(request, pk):
    """Editar un usuario existente."""
    user = get_object_or_404(User, pk=pk)
    form = UserEditForm(request.POST or None, request.FILES or None, instance=user)
    if form.is_valid():
        form.save()
        messages.success(request, f'Usuario «{user.username}» actualizado.')
        return redirect('usuarios:user_list')
    return render(request, 'usuarios/user_form.html', {
        'form': form,
        'titulo': f'Editar {user.username}',
        'editando': True,
        'object': user,
    })


@login_required
@permiso_required('usuarios.editar')
def user_toggle_active(request, pk):
    """Activar/desactivar un usuario (POST)."""
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, 'No podés desactivar tu propio usuario.')
        return redirect('usuarios:user_list')
    if request.method == 'POST':
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        estado = 'activado' if user.is_active else 'desactivado'
        messages.success(request, f'Usuario «{user.username}» {estado}.')
    return redirect('usuarios:user_list')


# ════════════════════════════════════════════════════════════════
# ROLES CRUD
# ════════════════════════════════════════════════════════════════

@login_required
@permiso_required('usuarios.ver')
def rol_list(request):
    """Lista de roles."""
    roles = Rol.objects.annotate(num_usuarios=Count('usuarios'))
    return render(request, 'usuarios/rol_list.html', {'roles': roles})


COLOR_PRESETS = ['#7c3aed', '#6366f1', '#2563eb', '#0891b2', '#059669', '#d97706', '#dc2626', '#db2777']


@login_required
@permiso_required('usuarios.editar')
def rol_create(request):
    """Crear un rol nuevo."""
    form_data = {}
    errores = {}

    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        color = request.POST.get('color', '#6366f1').strip()
        icono = request.POST.get('icono', 'fa-user-tag').strip()
        descripcion = request.POST.get('descripcion', '').strip()
        acceso_total = request.POST.get('acceso_total') == '1'
        permisos = ['__all__'] if acceso_total else request.POST.getlist('permisos')

        form_data = {'nombre': nombre, 'color': color, 'icono': icono, 'descripcion': descripcion}

        if not nombre:
            errores['nombre'] = 'El nombre del rol es obligatorio.'
        elif Rol.objects.filter(nombre=nombre).exists():
            errores['nombre'] = f'Ya existe un rol con el nombre «{nombre}».'

        if not errores:
            Rol.objects.create(
                nombre=nombre,
                color=color,
                icono=icono,
                descripcion=descripcion,
                permisos=permisos,
            )
            messages.success(request, f'Rol «{nombre}» creado correctamente.')
            return redirect('usuarios:rol_list')

    return render(request, 'usuarios/rol_form.html', {
        'titulo': 'Nuevo Rol',
        'permisos_disponibles': PERMISOS_DISPONIBLES,
        'todos_los_permisos': TODOS_LOS_PERMISOS,
        'rol_permisos': request.POST.getlist('permisos') if request.method == 'POST' else [],
        'es_acceso_total': request.POST.get('acceso_total') == '1' if request.method == 'POST' else False,
        'form_data': form_data,
        'errores': errores,
        'color_presets': COLOR_PRESETS,
    })


@login_required
@permiso_required('usuarios.editar')
def rol_edit(request, pk):
    """Editar un rol existente."""
    rol = get_object_or_404(Rol, pk=pk)
    form_data = {'nombre': rol.nombre, 'color': rol.color, 'icono': rol.icono, 'descripcion': rol.descripcion}
    errores = {}

    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        color = request.POST.get('color', '#6366f1').strip()
        icono = request.POST.get('icono', 'fa-user-tag').strip()
        descripcion = request.POST.get('descripcion', '').strip()
        acceso_total = request.POST.get('acceso_total') == '1'
        permisos = ['__all__'] if acceso_total else request.POST.getlist('permisos')

        form_data = {'nombre': nombre, 'color': color, 'icono': icono, 'descripcion': descripcion}

        if not nombre:
            errores['nombre'] = 'El nombre del rol es obligatorio.'
        elif Rol.objects.filter(nombre=nombre).exclude(pk=pk).exists():
            errores['nombre'] = f'Ya existe un rol con el nombre «{nombre}».'

        if not errores:
            rol.nombre = nombre
            rol.color = color
            rol.icono = icono
            rol.descripcion = descripcion
            rol.permisos = permisos
            rol.save()
            messages.success(request, f'Rol «{nombre}» actualizado.')
            return redirect('usuarios:rol_list')

    es_acceso_total = '__all__' in rol.permisos
    if request.method == 'POST':
        es_acceso_total = request.POST.get('acceso_total') == '1'

    rol_permisos = [p for p in rol.permisos if p != '__all__']
    if request.method == 'POST':
        rol_permisos = request.POST.getlist('permisos')

    return render(request, 'usuarios/rol_form.html', {
        'titulo': f'Editar Rol: {rol.nombre}',
        'rol': rol,
        'permisos_disponibles': PERMISOS_DISPONIBLES,
        'todos_los_permisos': TODOS_LOS_PERMISOS,
        'rol_permisos': rol_permisos,
        'es_acceso_total': es_acceso_total,
        'form_data': form_data,
        'errores': errores,
        'color_presets': COLOR_PRESETS,
    })


@login_required
@permiso_required('usuarios.editar')
def rol_delete(request, pk):
    """Eliminar un rol (POST). Reasigna usuarios a 'Sin rol'."""
    rol = get_object_or_404(Rol, pk=pk)
    if request.method == 'POST':
        num_usuarios = rol.usuarios.count()
        nombre = rol.nombre
        rol.usuarios.update(rol=None)  # Desasignar usuarios
        rol.delete()
        msg = f'Rol «{nombre}» eliminado.'
        if num_usuarios:
            msg += f' {num_usuarios} usuario(s) quedaron sin rol.'
        messages.success(request, msg)
    return redirect('usuarios:rol_list')


@login_required
def mi_perfil(request):
    """Vista del perfil propio del usuario autenticado con historial de acciones."""
    from auditoria.models import RegistroAuditoria
    from django.core.paginator import Paginator

    historial_qs = RegistroAuditoria.objects.filter(
        usuario=request.user
    ).order_by('-fecha')

    paginator = Paginator(historial_qs, 20)
    page = request.GET.get('page', 1)
    historial = paginator.get_page(page)

    return render(request, 'usuarios/mi_perfil.html', {
        'historial': historial,
    })
