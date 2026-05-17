"""Reglas de UI y persistencia según nombre del canal de venta."""

from __future__ import annotations

from .models import Cliente


def canal_modo_cliente(nombre_canal: str | None) -> str:
    """'uruguay' | 'mayorista' | 'otro' — Uruguay tiene prioridad sobre Mayorista en el texto."""
    n = (nombre_canal or '').lower()
    if 'uruguay' in n:
        return 'uruguay'
    if 'mayorista' in n:
        return 'mayorista'
    return 'otro'


def cliente_mayorista_uruguay() -> Cliente | None:
    """Cliente mayorista usado como predeterminado para canal Uruguay."""
    qs = Cliente.objects.filter(es_mayorista=True, is_deleted=False)
    return qs.filter(nombre__iexact='Uruguay').first() or qs.filter(nombre__icontains='uruguay').first()
