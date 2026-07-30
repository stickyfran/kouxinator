"""Signals del proyecto koux_flexible."""
from django.db.models.signals import post_migrate, post_save
from django.dispatch import receiver
from django.conf import settings


@receiver(post_migrate)
def crear_roles_default(sender, **kwargs):
    """Crea los roles predeterminados si no existen y migra usuarios de Groups."""
    # Solo ejecutar cuando migra la app 'usuarios' para evitar correr en cada post_migrate
    if sender.name != 'usuarios':
        return
    from usuarios.models import Rol, PerfilUsuario
    from koux_flexible.permisos import ROLES_PREDETERMINADOS

    for nombre, config in ROLES_PREDETERMINADOS.items():
        Rol.objects.get_or_create(
            nombre=nombre,
            defaults={
                'permisos': config['permisos'],
                'color': config['color'],
                'icono': config['icono'],
                'descripcion': config['descripcion'],
            },
        )

    # Migrar usuarios de Groups → PerfilUsuario (solo primera vez)
    from django.contrib.auth.models import User, Group
    for user in User.objects.all():
        perfil, created = PerfilUsuario.objects.get_or_create(user=user)
        if created and perfil.rol is None:
            # Intentar mapear grupo existente → rol
            grupo_names = set(user.groups.values_list('name', flat=True))
            for g_name in ('Admin', 'Operario', 'Vendedor'):
                if g_name in grupo_names:
                    try:
                        perfil.rol = Rol.objects.get(nombre=g_name)
                        perfil.save()
                    except Rol.DoesNotExist:
                        pass
                    break


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def crear_perfil_usuario(sender, instance, created, **kwargs):
    """Auto-crea PerfilUsuario cuando se crea un User."""
    if created:
        from usuarios.models import PerfilUsuario
        PerfilUsuario.objects.get_or_create(user=instance)
