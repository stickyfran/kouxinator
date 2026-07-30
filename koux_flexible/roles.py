"""Decoradores y utilidades para control de permisos granulares."""
from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def get_user_role(user):
    """Retorna el nombre del rol del usuario."""
    if user.is_superuser:
        return 'Admin'
    try:
        perfil = user.perfil
        if perfil.rol:
            return perfil.rol.nombre
    except Exception:
        pass
    return 'Sin rol'


def get_user_permisos(user):
    """Retorna el set de permisos del usuario."""
    if user.is_superuser:
        return {'__all__'}
    try:
        perfil = user.perfil
        if perfil.rol:
            return set(perfil.rol.permisos)
    except Exception:
        pass
    return set()


def tiene_permiso(user, *permisos):
    """Verifica si el usuario tiene al menos uno de los permisos dados."""
    if user.is_superuser:
        return True
    user_perms = get_user_permisos(user)
    if '__all__' in user_perms:
        return True
    return bool(set(permisos) & user_perms)


def permiso_required(*permisos):
    """Decorador que verifica permisos granulares.

    Superusers y roles con '__all__' siempre acceden.
    Uso: @permiso_required('ventas.crear', 'ventas.editar')
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if tiene_permiso(request.user, *permisos):
                return view_func(request, *args, **kwargs)
            messages.error(request, 'No tenés permisos para acceder a esta sección.')
            return redirect('ventas:dashboard')
        # Marker for audits/introspection (used by management commands)
        wrapper._permiso_required = tuple(permisos)  # type: ignore[attr-defined]
        return wrapper
    return decorator


# Backward-compatible alias (usado en tests y transición)
role_required = permiso_required
