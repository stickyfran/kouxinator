"""
Management command para generar remitos automáticos diarios por taller.
Agrupa todas las unidades terminadas/pagadas del día en un solo remito por taller.

Uso:  python manage.py generar_remitos_diarios [--fecha YYYY-MM-DD]
Cron: Programar en Windows Task Scheduler para las 18:00 ARG (hora de cierre del día hábil).

Si --fecha no se especifica, usa la fecha actual (hoy).
Es idempotente: si ya existe un remito automático para ese taller+fecha, lo saltea.
"""
from datetime import date, datetime
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone


def generar_remito_para_taller(taller, fecha_cierre=None):
    """
    Genera un RemitoTaller automático para un taller específico en una fecha dada.
    Agrupa todas las unidades pagadas/terminadas del día.
    Es idempotente: si ya existe, retorna None.

    Retorna el RemitoTaller creado, o None si:
    - Ya existe un remito automático para ese taller+fecha
    - No hay operaciones para ese taller en esa fecha
    """
    from produccion.models import RemitoTaller, PagoTaller, UnidadFisica
    from django.db.models import Q

    if fecha_cierre is None:
        fecha_cierre = timezone.localdate()

    inicio_dia = timezone.make_aware(
        datetime.combine(fecha_cierre, datetime.min.time())
    )
    fin_dia = timezone.make_aware(
        datetime.combine(fecha_cierre, datetime.max.time())
    )

    # Buscar remito existente o crear uno nuevo (aditivo)
    remito = RemitoTaller.objects.filter(
        taller=taller,
        fecha_cierre=fecha_cierre,
        es_automatico=True,
    ).first()

    unidades_del_dia = set()

    # ── Corte: unidades asignadas hoy O pagadas hoy ──
    if taller.tipo in ('CORTE', 'AMBOS'):
        qs_corte = UnidadFisica.objects.filter(
            is_deleted=False,
            taller_corte=taller,
        ).filter(
            Q(fecha_corte__range=(inicio_dia, fin_dia))
            | Q(pagado_corte=True, fecha_pago_corte__range=(inicio_dia, fin_dia))
        )
        unidades_del_dia.update(qs_corte.values_list('pk', flat=True))

    # ── Confección: unidades asignadas hoy O pagadas hoy O entradas a STOCK hoy ──
    if taller.tipo in ('CONFECCION', 'AMBOS'):
        qs_conf = UnidadFisica.objects.filter(
            is_deleted=False,
            taller_confeccion=taller,
        ).filter(
            Q(fecha_confeccion__range=(inicio_dia, fin_dia))
            | Q(pagado_confeccion=True, fecha_pago_confeccion__range=(inicio_dia, fin_dia))
            | Q(estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], fecha_stock__range=(inicio_dia, fin_dia))
        )
        unidades_del_dia.update(qs_conf.values_list('pk', flat=True))

    if not unidades_del_dia:
        return None

    if taller.tipo == 'CORTE':
        tipo_remito = 'CORTE'
    elif taller.tipo == 'CONFECCION':
        tipo_remito = 'CONFECCION'
    else:
        tipo_remito = 'MIXTO'

    with transaction.atomic():
        if remito:
            # Remito ya existe: agregar las unidades nuevas
            remito.unidades.add(*unidades_del_dia)
        else:
            # Crear remito nuevo
            remito = RemitoTaller.objects.create(
                taller=taller,
                tipo=tipo_remito,
                fecha_cierre=fecha_cierre,
                es_automatico=True,
                notas=(
                    f'Remito automático — cierre '
                    f'{fecha_cierre.strftime("%d/%m/%Y")}'
                ),
                registrado_por=None,
            )
            remito.unidades.set(unidades_del_dia)

        # Vincular PagoTaller del día a este remito
        pagos_del_dia = PagoTaller.objects.filter(
            taller=taller,
            fecha__range=(inicio_dia, fin_dia),
            remito_taller__isnull=True,
        )
        pagos_del_dia.update(remito_taller=remito)

    return remito


class Command(BaseCommand):
    help = 'Genera remitos automáticos diarios agrupando unidades terminadas/pagadas por taller.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fecha',
            type=str,
            default=None,
            help='Fecha de cierre en formato YYYY-MM-DD (default: hoy).',
        )

    def handle(self, *args, **options):
        from produccion.models import Taller, RemitoTaller

        if options['fecha']:
            try:
                fecha_cierre = datetime.strptime(options['fecha'], '%Y-%m-%d').date()
            except ValueError:
                self.stderr.write(self.style.ERROR(
                    f'Formato de fecha inválido: "{options["fecha"]}". Use YYYY-MM-DD.'
                ))
                return
        else:
            fecha_cierre = timezone.localdate()

        talleres = Taller.objects.filter(is_deleted=False).order_by('nombre')
        creados = 0

        self.stdout.write(
            f'Generando remitos automáticos para {fecha_cierre.strftime("%d/%m/%Y")}...'
        )

        for taller in talleres:
            # Contar unidades antes para saber si es nuevo o actualización
            existing = RemitoTaller.objects.filter(
                taller=taller,
                fecha_cierre=fecha_cierre,
                es_automatico=True,
            ).first()
            before_count = existing.unidades.count() if existing else 0

            remito = generar_remito_para_taller(taller, fecha_cierre)
            if remito:
                after_count = remito.unidades.count()
                if before_count == 0:
                    self.stdout.write(
                        f'  [OK] [{taller.nombre}] Remito #{remito.pk} '
                        f'({remito.tipo}) — {after_count} unidades.'
                    )
                    creados += 1
                elif after_count > before_count:
                    agregadas = after_count - before_count
                    self.stdout.write(
                        f'  [+] [{taller.nombre}] Remito #{remito.pk} '
                        f'actualizado: +{agregadas} unidad(es) '
                        f'(total: {after_count}).'
                    )
                else:
                    self.stdout.write(
                        f'  [=] [{taller.nombre}] Remito #{remito.pk} '
                        f'sin cambios ({after_count} unidades).'
                    )
            else:
                self.stdout.write(
                    f'  [{taller.nombre}] Sin operaciones para {fecha_cierre}.'
                )

        self.stdout.write(
            self.style.SUCCESS(
                f'Proceso completado: {creados} remito(s) generado(s) '
                f'para {fecha_cierre.strftime("%d/%m/%Y")}.'
            )
        )
