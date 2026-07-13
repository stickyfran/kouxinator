import datetime
from decimal import Decimal
from django.utils import timezone
from django.db.models import Sum
from fiscal.models import ConfiguracionFiscal, ComprobanteVenta, ComprobanteCompra, TopeMonotributo

def obtener_datos_monotributo():
    """
    Calcula la facturación acumulada de los últimos 12 meses móviles (365 días),
    la compara con los topes de su categoría y calcula la relación de gastos (compras).
    """
    config = ConfiguracionFiscal.get()
    
    if not config.es_monotributo:
        return None

    hoy = timezone.now().date()
    hace_un_ano = hoy - datetime.timedelta(days=365)

    # 1. Ventas acumuladas 12 meses (solo aprobadas y no anuladas)
    ventas_acumuladas = ComprobanteVenta.objects.filter(
        anulado=False,
        resultado='A',
        fecha_emision__range=[hace_un_ano, hoy]
    ).aggregate(total_ventas=Sum('total'))['total_ventas'] or Decimal('0.00')

    # 2. Compras acumuladas 12 meses
    compras_acumuladas = ComprobanteCompra.objects.filter(
        fecha_emision__range=[hace_un_ano, hoy]
    ).aggregate(total_compras=Sum('total'))['total_compras'] or Decimal('0.00')

    # 3. Obtener escala de la categoría actual del contribuyente
    cat_letra = config.categoria_monotributo.strip().upper() or 'A'
    
    # Buscar tope vigente para hoy
    tope = TopeMonotributo.objects.filter(
        categoria=cat_letra,
        vigente_desde__lte=hoy
    ).order_by('-vigente_desde').first()

    if tope:
        # En la actividad configurada (cosas muebles), el límite es tope_anual_bienes.
        tope_anual = tope.tope_anual_bienes if tope.tope_anual_bienes > 0 else tope.tope_anual_servicios
    else:
        # Fallback si no hay escalas configuradas
        tope_anual = Decimal('7813063.45')

    # Porcentaje de consumo del límite
    porcentaje_limite = (ventas_acumuladas / tope_anual * 100) if tope_anual > 0 else Decimal('0.00')
    porcentaje_limite = porcentaje_limite.quantize(Decimal('0.01'))

    # Comparación de Gastos vs. Ventas
    ratio_gastos_ventas = (compras_acumuladas / ventas_acumuladas * 100) if ventas_acumuladas > 0 else Decimal('0.00')
    ratio_gastos_ventas = ratio_gastos_ventas.quantize(Decimal('0.01'))

    # Determinar categoría proyectada
    proxima_escala = TopeMonotributo.objects.filter(
        vigente_desde__lte=hoy,
        tope_anual_bienes__gte=ventas_acumuladas
    ).order_by('tope_anual_bienes').first()

    categoria_proyectada = proxima_escala.categoria if proxima_escala else 'Excluido'

    # Próximo vencimiento (día 20)
    if hoy.day <= 20:
        proximo_pago = datetime.date(hoy.year, hoy.month, 20)
    else:
        if hoy.month == 12:
            proximo_pago = datetime.date(hoy.year + 1, 1, 20)
        else:
            proximo_pago = datetime.date(hoy.year, hoy.month + 1, 20)

    # Obtener todas las escalas vigentes para pasarlas al frontend
    escalas = []
    for cat in ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
        t = TopeMonotributo.objects.filter(
            categoria=cat,
            vigente_desde__lte=hoy
        ).order_by('-vigente_desde').first()
        if t:
            lim = t.tope_anual_bienes if t.tope_anual_bienes > 0 else t.tope_anual_servicios
            escalas.append({
                'categoria': cat,
                'limite': float(lim)
            })
    escalas.sort(key=lambda x: x['limite'])
    dias_para_pago = (proximo_pago - hoy).days

    return {
        'ventas_acumuladas': ventas_acumuladas,
        'compras_acumuladas': compras_acumuladas,
        'categoria_actual': cat_letra,
        'tope_anual_categoria': tope_anual,
        'porcentaje_limite': porcentaje_limite,
        'ratio_gastos_ventas': ratio_gastos_ventas,
        'categoria_proyectada': categoria_proyectada,
        'proximo_pago': proximo_pago,
        'dias_para_pago': dias_para_pago,
        'escalas': escalas,
    }
