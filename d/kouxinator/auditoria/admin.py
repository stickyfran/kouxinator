from django.contrib import admin
from .models import RegistroAuditoria


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ['fecha', 'usuario', 'accion', 'modelo', 'objeto_repr', 'ip']
    list_filter = ['accion', 'modelo', 'fecha']
    search_fields = ['objeto_repr', 'usuario__username']
    readonly_fields = ['usuario', 'accion', 'modelo', 'objeto_id', 'objeto_repr', 'cambios', 'ip', 'fecha']
    date_hierarchy = 'fecha'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
