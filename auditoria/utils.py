"""
Funciones utilitarias para registrar auditoría de forma sencilla desde las views.

Uso:
    from auditoria.utils import audit_crear, audit_editar, audit_eliminar, snapshot

    # Antes de editar, capturá el estado previo:
    antes = snapshot(objeto)

    # Después de guardar:
    audit_crear(request, objeto)
    audit_editar(request, objeto, antes)
    audit_eliminar(request, objeto)
"""
from decimal import Decimal
from datetime import date, datetime
from django.db.models.fields.files import FieldFile
from django.forms.models import model_to_dict
from .models import RegistroAuditoria


def _get_ip(request):
    """Extrae la IP del request."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def _serialize_value(val):
    """Convierte valores a tipos serializables JSON."""
    if val is None:
        return None
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    if isinstance(val, FieldFile):
        return val.name if val else None
    if hasattr(val, 'pk'):
        return str(val)
    return val


def snapshot(obj):
    """Toma una foto del estado actual de un objeto (dict campo→valor)."""
    data = model_to_dict(obj)
    return {k: _serialize_value(v) for k, v in data.items()}


def _compute_diff(antes, despues):
    """Calcula las diferencias entre dos snapshots."""
    cambios = {}
    all_keys = set(antes.keys()) | set(despues.keys())
    for key in all_keys:
        old_val = antes.get(key)
        new_val = despues.get(key)
        if old_val != new_val:
            cambios[key] = {
                'old': old_val,
                'new': new_val,
            }
    return cambios


def _model_label(obj):
    """Devuelve el nombre legible del modelo."""
    return obj._meta.verbose_name.title() if hasattr(obj, '_meta') else type(obj).__name__


def audit_crear(request, obj):
    """Registra la creación de un objeto."""
    datos = snapshot(obj)
    RegistroAuditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion='CREAR',
        modelo=_model_label(obj),
        objeto_id=obj.pk,
        objeto_repr=str(obj)[:255],
        cambios={k: {'old': None, 'new': v} for k, v in datos.items()},
        ip=_get_ip(request),
    )


def audit_editar(request, obj, antes):
    """Registra la edición de un objeto. `antes` es el snapshot previo."""
    despues = snapshot(obj)
    diff = _compute_diff(antes, despues)
    if not diff:
        return  # Sin cambios reales, no registrar
    RegistroAuditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion='EDITAR',
        modelo=_model_label(obj),
        objeto_id=obj.pk,
        objeto_repr=str(obj)[:255],
        cambios=diff,
        ip=_get_ip(request),
    )


def audit_eliminar(request, obj):
    """Registra la eliminación de un objeto."""
    datos = snapshot(obj)
    RegistroAuditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion='ELIMINAR',
        modelo=_model_label(obj),
        objeto_id=obj.pk,
        objeto_repr=str(obj)[:255],
        cambios={k: {'old': v, 'new': None} for k, v in datos.items()},
        ip=_get_ip(request),
    )


def audit_bulk_crear(request, objs, modelo_label=None):
    """Registra la creación masiva de objetos."""
    if not objs:
        return
    label = modelo_label or _model_label(objs[0])
    RegistroAuditoria.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        accion='CREAR',
        modelo=label,
        objeto_id=None,
        objeto_repr=f'Lote de {len(objs)} {label}(s)',
        cambios={'cantidad': len(objs)},
        ip=_get_ip(request),
    )


def audit_bulk_editar(request, edits):
    """Registra ediciones masivas. `edits` = [(obj, antes_snapshot), ...]."""
    if not edits:
        return
    ip = _get_ip(request)
    usuario = request.user if request.user.is_authenticated else None
    registros = []
    for obj, antes in edits:
        despues = snapshot(obj)
        diff = _compute_diff(antes, despues)
        if diff:
            registros.append(RegistroAuditoria(
                usuario=usuario,
                accion='EDITAR',
                modelo=_model_label(obj),
                objeto_id=obj.pk,
                objeto_repr=str(obj)[:255],
                cambios=diff,
                ip=ip,
            ))
    if registros:
        RegistroAuditoria.objects.bulk_create(registros)


def audit_bulk_eliminar(request, items):
    """Registra eliminaciones masivas. `items` = [(obj, datos_snapshot), ...]."""
    if not items:
        return
    ip = _get_ip(request)
    usuario = request.user if request.user.is_authenticated else None
    registros = []
    for obj, datos in items:
        registros.append(RegistroAuditoria(
            usuario=usuario,
            accion='ELIMINAR',
            modelo=_model_label(obj),
            objeto_id=obj.pk,
            objeto_repr=str(obj)[:255],
            cambios={k: {'old': v, 'new': None} for k, v in datos.items()},
            ip=ip,
        ))
    if registros:
        RegistroAuditoria.objects.bulk_create(registros)
