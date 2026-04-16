from django.db import models
from django.conf import settings


class RegistroAuditoria(models.Model):
    """Registra cada creación, edición o eliminación en el sistema."""

    ACCIONES = [
        ('CREAR', 'Crear'),
        ('EDITAR', 'Editar'),
        ('ELIMINAR', 'Eliminar'),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='auditorias',
    )
    accion = models.CharField(max_length=10, choices=ACCIONES)
    modelo = models.CharField(max_length=80, help_text='Nombre del modelo afectado')
    objeto_id = models.PositiveIntegerField(null=True, blank=True)
    objeto_repr = models.CharField(max_length=255, help_text='Representación textual del objeto')
    cambios = models.JSONField(
        default=dict, blank=True,
        help_text='Diff de cambios en formato {campo: {old, new}}',
    )
    ip = models.GenericIPAddressField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Registro de auditoría'
        verbose_name_plural = 'Registros de auditoría'

    def __str__(self):
        return f'{self.get_accion_display()} {self.modelo} — {self.objeto_repr}'

    @property
    def cambios_lista(self):
        """Devuelve los cambios como lista de dicts para iterar en template."""
        if not self.cambios:
            return []
        items = []
        for campo, vals in self.cambios.items():
            if isinstance(vals, dict):
                items.append({
                    'campo': campo,
                    'anterior': vals.get('old', '—'),
                    'nuevo': vals.get('new', '—'),
                })
            else:
                items.append({'campo': campo, 'anterior': '—', 'nuevo': str(vals)})
        return items

    @property
    def icono_accion(self):
        return {
            'CREAR': 'fa-plus-circle text-emerald-500',
            'EDITAR': 'fa-pen-to-square text-amber-500',
            'ELIMINAR': 'fa-trash text-red-500',
        }.get(self.accion, 'fa-circle text-slate-400')

    @property
    def badge_accion(self):
        return {
            'CREAR': 'bg-emerald-100 text-emerald-700',
            'EDITAR': 'bg-amber-100 text-amber-700',
            'ELIMINAR': 'bg-red-100 text-red-700',
        }.get(self.accion, 'bg-slate-100 text-slate-700')
