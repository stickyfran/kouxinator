"""Modelos del sistema de roles y perfiles de usuario."""
from django.core.files.storage import default_storage
from django.db import models
from django.conf import settings


class Rol(models.Model):
    """Rol con permisos granulares (reemplaza al sistema de Groups)."""
    nombre = models.CharField(max_length=50, unique=True)
    permisos = models.JSONField(
        default=list,
        help_text='Lista de códigos de permiso, ej: ["ventas.ver", "ventas.crear"]. "__all__" = acceso total.',
    )
    color = models.CharField(max_length=7, default='#6366f1')
    icono = models.CharField(max_length=50, default='fa-user-tag')
    descripcion = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Rol'
        verbose_name_plural = 'Roles'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def tiene_permiso(self, permiso):
        """Verifica si este rol tiene el permiso dado."""
        return '__all__' in self.permisos or permiso in self.permisos

    def tiene_todos(self):
        """Retorna True si el rol tiene acceso total."""
        return '__all__' in self.permisos


class PerfilUsuario(models.Model):
    """Extiende User con un FK a Rol."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='perfil',
    )
    rol = models.ForeignKey(
        Rol,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='usuarios',
    )
    avatar = models.ImageField(
        upload_to='avatars/',
        null=True,
        blank=True,
        help_text='Imagen WebP cuadrada, máx. 720p. Se auto-escalará si es más grande.',
    )

    class Meta:
        verbose_name = 'Perfil de usuario'
        verbose_name_plural = 'Perfiles de usuarios'

    def __str__(self):
        return f'{self.user.username} — {self.rol or "Sin rol"}'

    def save(self, *args, **kwargs):
        if self.avatar:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.avatar)
        super().save(*args, **kwargs)

    @property
    def get_avatar_url(self):
        """Retorna la URL del avatar solo si el archivo existe en disco."""
        if self.avatar and default_storage.exists(self.avatar.name):
            return self.avatar.url
        return None
