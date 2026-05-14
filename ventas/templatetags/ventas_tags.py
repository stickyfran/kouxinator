from django import template
from django.core.cache import cache
from decimal import Decimal, InvalidOperation

register = template.Library()

@register.filter
def get_item(dictionary, key):
    """Get item from dictionary by key."""
    if isinstance(dictionary, dict):
        return dictionary.get(key, 0)
    return 0


def _get_formato():
    """Return the current price format code, cached for 60 s."""
    fmt = cache.get('_precio_formato')
    if fmt is None:
        try:
            from produccion.models import ConfiguracionSistema
            fmt = ConfiguracionSistema.get_solo().formato_precio
        except Exception:
            fmt = 'DOT_MIL'
        cache.set('_precio_formato', fmt, 60)
    return fmt


@register.filter
def pesos(value):
    """
    Format a number as a price according to the system's configured format:
      DOT_MIL      →  1.000         (dot thousands, no decimals)
      COMMA_MIL    →  1,000         (comma thousands, no decimals)
      DOT_MIL_DEC  →  1.000,50      (dot thousands, comma decimal)
      SIN_SEP      →  1000          (no separator, no decimals)
    """
    try:
        d = Decimal(str(value))
    except (ValueError, TypeError, InvalidOperation):
        return value

    fmt = _get_formato()

    if fmt == 'DOT_MIL':
        return f"{int(d.to_integral_value()):,}".replace(",", ".")
    elif fmt == 'COMMA_MIL':
        return f"{int(d.to_integral_value()):,}"
    elif fmt == 'DOT_MIL_DEC':
        # e.g. 1234.50 → "1.234,50"
        formatted = f"{d:,.2f}"          # "1,234.50"
        return formatted.replace(",", "X").replace(".", ",").replace("X", ".")
    else:  # SIN_SEP
        return str(int(d.to_integral_value()))


@register.filter
def money_js_num(value):
    """Número en string parseable por JS (punto decimal) para toggles ARS/USD en reportes."""
    try:
        d = Decimal(str(value))
        return format(d, 'f')
    except (ValueError, TypeError, InvalidOperation):
        return '0'


@register.filter
def split_first_arrow(label):
    """
    Split a label like 'Punto miles, sin decimales  →  1.000'
    into a list ['Punto miles, sin decimales  ', '  1.000'].
    Used in the ajustes price-format selector.
    """
    parts = label.split('→', 1)
    if len(parts) == 2:
        return [parts[0].strip(), parts[1].strip()]
    return [label, '']
