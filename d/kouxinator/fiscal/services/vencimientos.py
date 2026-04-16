"""
fiscal/services/vencimientos.py — Cálculo de vencimientos fiscales.

Calcula las fechas de vencimiento de obligaciones tributarias según
la terminación de CUIT del contribuyente, para un período dado.

Calendario (RI + CM):
  - IVA (Libro IVA Digital / F.2002): días 18-22 según terminación CUIT
  - IIBB CABA (AGIP): días 13-17 según terminación CUIT
  - IIBB Bs.As. (ARBA): días 13-17 según terminación CUIT
  - CM SIFERE: días 15-19 según terminación CUIT
"""

import logging
from datetime import date, timedelta

from fiscal.models import ConfiguracionFiscal

logger = logging.getLogger(__name__)


# ── Tablas de vencimiento por terminación de CUIT (último dígito) ──
# Formato: {ultimo_digito: día_del_mes}

VTO_IVA = {
    0: 18, 1: 18,
    2: 19, 3: 19,
    4: 20, 5: 20,
    6: 21, 7: 21,
    8: 22, 9: 22,
}

VTO_IIBB_CABA = {
    0: 13, 1: 13,
    2: 14, 3: 14,
    4: 15, 5: 15,
    6: 16, 7: 16,
    8: 17, 9: 17,
}

VTO_IIBB_GBA = {
    0: 13, 1: 13,
    2: 14, 3: 14,
    4: 15, 5: 15,
    6: 16, 7: 16,
    8: 17, 9: 17,
}

VTO_SIFERE = {
    0: 15, 1: 15,
    2: 16, 3: 16,
    4: 17, 5: 17,
    6: 18, 7: 18,
    8: 19, 9: 19,
}


def _ultimo_digito_cuit(cuit: str) -> int:
    """Extrae el último dígito del CUIT."""
    digitos = ''.join(c for c in (cuit or '') if c.isdigit())
    if digitos:
        return int(digitos[-1])
    return 0


def _fecha_vencimiento(anio: int, mes: int, dia: int) -> date:
    """
    Construye fecha de vencimiento. Si el día excede los días del mes,
    usa el último día del mes. Si cae en fin de semana, posterga a lunes.
    """
    import calendar
    max_dia = calendar.monthrange(anio, mes)[1]
    dia = min(dia, max_dia)
    d = date(anio, mes, dia)

    # Si cae sábado (5) → lunes; domingo (6) → lunes
    if d.weekday() == 5:  # sábado
        d += timedelta(days=2)
    elif d.weekday() == 6:  # domingo
        d += timedelta(days=1)

    return d


def calcular_vencimientos(periodo: str, config: ConfiguracionFiscal = None) -> list[dict]:
    """
    Calcula los vencimientos fiscales para el período dado.

    Los vencimientos del período YYYY-MM vencen el mes SIGUIENTE.
    Ej: período 2026-02 → IVA vence en marzo 2026.

    Args:
        periodo: 'YYYY-MM' (el período fiscal, NO el mes de vencimiento)
        config: ConfiguracionFiscal (si None, se obtiene automáticamente)

    Returns:
        Lista de dicts con:
          - nombre (str)
          - periodo_fiscal (str)
          - fecha_vto (date)
          - formulario (str)
          - estado ('pendiente', 'proximo', 'vencido')
          - dias_restantes (int)
          - icono (str)
          - color (str)
    """
    if config is None:
        config = ConfiguracionFiscal.get()

    digito = _ultimo_digito_cuit(config.cuit)
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    # El vencimiento es el mes siguiente al período fiscal
    if mes == 12:
        vto_anio, vto_mes = anio + 1, 1
    else:
        vto_anio, vto_mes = anio, mes + 1

    hoy = date.today()
    vencimientos = []

    # ── IVA (DDJJ mensual / Libro IVA Digital) ──
    if not config.es_monotributo:
        dia_iva = VTO_IVA.get(digito, 20)
        fecha_iva = _fecha_vencimiento(vto_anio, vto_mes, dia_iva)
        vencimientos.append({
            'nombre': 'IVA (Libro IVA Digital)',
            'periodo_fiscal': periodo,
            'fecha_vto': fecha_iva,
            'formulario': 'F.2002 / Libro IVA Digital',
            'icono': 'fas fa-book',
            'color': 'violet',
            'url_accion': 'fiscal:libro_iva',
        })

    # ── IIBB CABA (AGIP) ──
    from fiscal.models import Jurisdiccion
    tiene_caba = Jurisdiccion.objects.filter(codigo=901, activa=True).exists()
    if tiene_caba:
        dia_caba = VTO_IIBB_CABA.get(digito, 15)
        fecha_caba = _fecha_vencimiento(vto_anio, vto_mes, dia_caba)
        vencimientos.append({
            'nombre': 'IIBB CABA (AGIP)',
            'periodo_fiscal': periodo,
            'fecha_vto': fecha_caba,
            'formulario': 'VyP Web AGIP',
            'icono': 'fas fa-building-columns',
            'color': 'blue',
            'url_accion': 'fiscal:sifere',
        })

    # ── IIBB Buenos Aires (ARBA) ──
    tiene_gba = Jurisdiccion.objects.filter(codigo=902, activa=True).exists()
    if tiene_gba:
        dia_gba = VTO_IIBB_GBA.get(digito, 15)
        fecha_gba = _fecha_vencimiento(vto_anio, vto_mes, dia_gba)
        vencimientos.append({
            'nombre': 'IIBB Bs.As. (ARBA)',
            'periodo_fiscal': periodo,
            'fecha_vto': fecha_gba,
            'formulario': 'DDJJ Web ARBA',
            'icono': 'fas fa-landmark',
            'color': 'emerald',
            'url_accion': 'fiscal:sifere',
        })

    # ── CM SIFERE ──
    if config.nro_inscripcion_cm:
        dia_sifere = VTO_SIFERE.get(digito, 17)
        fecha_sifere = _fecha_vencimiento(vto_anio, vto_mes, dia_sifere)
        vencimientos.append({
            'nombre': 'Convenio Multilateral (SIFERE)',
            'periodo_fiscal': periodo,
            'fecha_vto': fecha_sifere,
            'formulario': 'SI 6 / SIFERE Web',
            'icono': 'fas fa-scale-balanced',
            'color': 'pink',
            'url_accion': 'fiscal:sifere',
        })

    # ── Monotributo cuota mensual ──
    if config.es_monotributo:
        # Monotributo vence el día 20 del mes siguiente
        fecha_mono = _fecha_vencimiento(vto_anio, vto_mes, 20)
        vencimientos.append({
            'nombre': 'Monotributo (cuota mensual)',
            'periodo_fiscal': periodo,
            'fecha_vto': fecha_mono,
            'formulario': 'VEP / débito automático',
            'icono': 'fas fa-receipt',
            'color': 'amber',
            'url_accion': None,
        })

    # ── Calcular estado de cada vencimiento ──
    for v in vencimientos:
        delta = (v['fecha_vto'] - hoy).days
        v['dias_restantes'] = delta
        if delta < 0:
            v['estado'] = 'vencido'
        elif delta <= 5:
            v['estado'] = 'proximo'
        else:
            v['estado'] = 'pendiente'

    # Ordenar por fecha
    vencimientos.sort(key=lambda v: v['fecha_vto'])

    return vencimientos


def proximos_vencimientos(meses: int = 2) -> list[dict]:
    """
    Calcula los vencimientos de los próximos meses.

    Args:
        meses: Cantidad de períodos a incluir (default 2: actual + anterior)

    Returns:
        Lista de vencimientos combinada y ordenada por fecha.
    """
    from datetime import date
    config = ConfiguracionFiscal.get()
    hoy = date.today()

    todos = []
    for offset in range(-1, meses):
        # Calcular período
        m = hoy.month + offset
        y = hoy.year
        while m < 1:
            m += 12
            y -= 1
        while m > 12:
            m -= 12
            y += 1
        periodo = f'{y}-{m:02d}'
        todos.extend(calcular_vencimientos(periodo, config))

    # Deduplicar (mismo nombre + misma fecha)
    vistos = set()
    unicos = []
    for v in sorted(todos, key=lambda x: x['fecha_vto']):
        llave = (v['nombre'], v['fecha_vto'])
        if llave not in vistos:
            vistos.add(llave)
            unicos.append(v)

    return unicos
