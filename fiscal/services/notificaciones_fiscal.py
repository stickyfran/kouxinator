"""
fiscal/services/notificaciones_fiscal.py — Generación de alertas fiscales.

Crea notificaciones usando la app `notificaciones` para alertar
sobre vencimientos, facturas sin CAE y límites de Monotributo.

Diseñado para ejecutarse periódicamente (management command, cron, Celery)
o llamarse desde el dashboard.
"""

import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from fiscal.models import (
    ConfiguracionFiscal, ComprobanteVenta, RetencionSufrida, TopeMonotributo,
)

logger = logging.getLogger(__name__)


def generar_alertas_fiscales() -> int:
    """
    Genera notificaciones fiscales si se cumplen las condiciones.
    Evita duplicados verificando notificaciones no leídas con mismo título.

    Returns:
        Cantidad de notificaciones creadas.
    """
    from notificaciones.models import Notificacion

    count = 0
    config = ConfiguracionFiscal.get()
    hoy = timezone.now().date()

    # ── 1. Facturas sin CAE (más de 24hs) ──
    facturas_sin_cae = ComprobanteVenta.objects.filter(
        Q(cae='') | Q(cae__isnull=True),
        resultado='P',
        created_at__lt=timezone.now() - timedelta(hours=24),
    ).count()

    if facturas_sin_cae > 0:
        titulo = f'{facturas_sin_cae} factura(s) sin CAE'
        if not Notificacion.objects.filter(titulo=titulo, leida=False).exists():
            Notificacion.objects.create(
                tipo='ALERTA',
                titulo=titulo,
                mensaje=(
                    f'Hay {facturas_sin_cae} comprobante(s) de venta pendientes de '
                    f'autorización por ARCA desde hace más de 24 horas. '
                    f'Verificá la conexión con los servicios de ARCA.'
                ),
                enlace='/fiscal/comprobantes-venta/?resultado=P',
            )
            count += 1

    # ── 2. Vencimientos próximos (menos de 5 días) ──
    from fiscal.services.vencimientos import proximos_vencimientos
    vencimientos = proximos_vencimientos(meses=2)

    for v in vencimientos:
        if v['estado'] in ('proximo', 'vencido'):
            titulo = f'Vto. {v["nombre"]} – {v["periodo_fiscal"]}'
            if not Notificacion.objects.filter(titulo=titulo, leida=False).exists():
                estado_label = 'VENCIDO' if v['estado'] == 'vencido' else 'PRÓXIMO'
                Notificacion.objects.create(
                    tipo='ALERTA' if v['estado'] == 'vencido' else 'INFO',
                    titulo=titulo,
                    mensaje=(
                        f'{estado_label}: {v["nombre"]} del período {v["periodo_fiscal"]} '
                        f'{"venció" if v["estado"] == "vencido" else "vence"} el '
                        f'{v["fecha_vto"].strftime("%d/%m/%Y")} '
                        f'({v["formulario"]}).'
                    ),
                    enlace='/fiscal/',
                )
                count += 1

    # ── 3. Retenciones sin conciliar (más de 20 pendientes) ──
    rets_pendientes = RetencionSufrida.objects.filter(
        aplicada_ddjj=False,
    ).count()

    if rets_pendientes > 20:
        titulo = f'{rets_pendientes} retenciones sin aplicar en DDJJ'
        if not Notificacion.objects.filter(titulo=titulo, leida=False).exists():
            Notificacion.objects.create(
                tipo='INFO',
                titulo=titulo,
                mensaje=(
                    f'Tenés {rets_pendientes} retenciones/percepciones sufridas que '
                    f'no fueron aplicadas en ninguna DDJJ. Revisá la sección de '
                    f'retenciones y ejecutá la conciliación automática.'
                ),
                enlace='/fiscal/importar-retenciones/',
            )
            count += 1

    # ── 4. Alerta Monotributo (tope facturación) ──
    if config.es_monotributo and config.categoria_monotributo:
        tope = TopeMonotributo.objects.filter(
            categoria=config.categoria_monotributo,
            vigente_hasta__isnull=True,
        ).first()

        if tope:
            from datetime import date
            inicio_12m = date(hoy.year - 1, hoy.month, 1)
            facturado_12m = ComprobanteVenta.objects.filter(
                fecha_emision__gte=inicio_12m,
                resultado='A',
                anulado=False,
            ).aggregate(total=Sum('total'))['total'] or Decimal('0')

            if tope.tope_anual_bienes > 0:
                pct = (facturado_12m / tope.tope_anual_bienes * 100).quantize(Decimal('0.1'))
                if pct >= 80:
                    titulo = f'Monotributo Cat. {config.categoria_monotributo}: {pct}% del tope'
                    if not Notificacion.objects.filter(titulo=titulo, leida=False).exists():
                        Notificacion.objects.create(
                            tipo='ALERTA',
                            titulo=titulo,
                            mensaje=(
                                f'Facturación últimos 12 meses: ${facturado_12m:,.2f} '
                                f'({pct}% del tope de ${tope.tope_anual_bienes:,.2f} '
                                f'para categoría {config.categoria_monotributo}). '
                                f'¡Riesgo de exclusión del régimen!'
                            ),
                            enlace='/fiscal/',
                        )
                        count += 1

    logger.info(f'Alertas fiscales: {count} notificaciones creadas')
    return count
