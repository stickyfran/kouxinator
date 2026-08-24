"""
Signals para integridad de datos en remitos automáticos.

Actúan como "persecución de estados": si un pago o unidad se modifica/elimina,
las unidades afectadas se remueven automáticamente del RemitoTaller automático
del día. Si el remito queda vacío, se elimina.

No afecta remitos manuales (es_automatico=False) ni remitos de otros días.
"""
from datetime import datetime

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import PagoTaller, RemitoTaller, UnidadFisica


def _remover_de_remito_automatico(unidad, taller):
    """
    Busca el RemitoTaller automático del día que contenga esta unidad
    y la remueve de la M2M. Si el remito se queda con 0 unidades, lo elimina.
    """
    hoy = timezone.localdate()
    inicio_dia = timezone.make_aware(
        datetime.combine(hoy, datetime.min.time())
    )
    fin_dia = timezone.make_aware(
        datetime.combine(hoy, datetime.max.time())
    )

    remitos = list(
        RemitoTaller.objects.filter(
            taller=taller,
            es_automatico=True,
            fecha__range=(inicio_dia, fin_dia),
            unidades__pk=unidad.pk,
        ).distinct()
    )

    for remito in remitos:
        remito.unidades.remove(unidad)
        if remito.unidades.count() == 0:
            remito.delete()


@receiver(post_delete, sender=PagoTaller)
def _on_pago_taller_deleted(sender, instance, **kwargs):
    """
    Cuando se elimina un PagoTaller, sus unidades quedan con pagado_*=False.
    Las removemos del remito automático del día correspondiente.
    """
    for unidad in instance.unidades.all():
        taller = instance.taller
        if taller:
            _remover_de_remito_automatico(unidad, taller)


@receiver(post_save, sender=UnidadFisica)
def _on_unidad_fisica_changed(sender, instance, **kwargs):
    """
    Mantiene la integridad de los remitos automáticos del día:

    ACCIONES DE GENERACIÓN (al asignar trabajo hoy):
    - Si la unidad se asigna a taller_corte HOY → generar remito para ese taller
    - Si la unidad se asigna a taller_confeccion HOY → generar remito para ese taller

    ACCIONES DE REMOCIÓN (al perder pago/estado):
    - Si pagado_corte o pagado_confeccion cambia a False → remover del remito
    - Si sale del estado STOCK → remover del remito
    - Si se desasigna del taller (taller_*=None) → remover del remito del taller anterior
    """
    from produccion.management.commands.generar_remitos_diarios import (
        generar_remito_para_taller,
    )

    if not instance.pk:
        return

    hoy = timezone.localdate()

    # ── Corte: asignación hoy → generar remito ──
    if instance.taller_corte_id and instance.fecha_corte:
        fecha_corte_local = timezone.localtime(instance.fecha_corte).date()
        if fecha_corte_local == hoy:
            generar_remito_para_taller(instance.taller_corte)

    # ── Confección: asignación hoy → generar remito ──
    if instance.taller_confeccion_id and instance.fecha_confeccion:
        fecha_conf_local = timezone.localtime(instance.fecha_confeccion).date()
        if fecha_conf_local == hoy:
            generar_remito_para_taller(instance.taller_confeccion)

    # ── Remociones: pérdida de pago o cambio de estado ──
    if instance.taller_corte_id and not instance.pagado_corte:
        _remover_de_remito_automatico(instance, instance.taller_corte)

    if instance.taller_confeccion_id:
        if not instance.pagado_confeccion:
            _remover_de_remito_automatico(instance, instance.taller_confeccion)
        elif instance.estado_produccion not in ('STOCK', 'VENDIDO', 'PERSONALIZADA'):
            _remover_de_remito_automatico(instance, instance.taller_confeccion)
