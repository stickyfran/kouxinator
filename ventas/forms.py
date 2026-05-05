from django import forms
from django.forms import inlineformset_factory
from django.db.models import Q
from decimal import Decimal
from .models import CanalVenta, EstadoPedido, Pedido, DetallePedido, Cliente, MetodoPago, EsquemaPrecioCanal, PagoPedido
from produccion.models import UnidadFisica


class ClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = ['nombre', 'telefono', 'email', 'direccion', 'es_mayorista', 'notas']
        widgets = {
            'direccion': forms.Textarea(attrs={'rows': 2}),
            'notas': forms.Textarea(attrs={'rows': 3}),
        }


class MetodoPagoForm(forms.ModelForm):
    class Meta:
        model = MetodoPago
        fields = ['nombre', 'activo']


class CanalVentaForm(forms.ModelForm):
    class Meta:
        model = CanalVenta
        fields = ['nombre', 'color']
        widgets = {
            'color': forms.TextInput(attrs={'type': 'color'}),
        }


EsquemaPrecioCanalFormSet = inlineformset_factory(
    CanalVenta, EsquemaPrecioCanal,
    fields=['metodo_pago', 'porcentaje'],
    extra=0,
    can_delete=True,
)


class EstadoPedidoForm(forms.ModelForm):
    class Meta:
        model = EstadoPedido
        fields = ['nombre', 'color', 'icono']
        widgets = {
            'color': forms.TextInput(attrs={'type': 'color'}),
        }


_INP = 'w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition'
_SEL = _INP + ' bg-white'


class PedidoForm(forms.ModelForm):
    # PrecioFormatter convierte "0" a "" antes del submit, así que hacemos el campo
    # opcional y lo normalizamos a Decimal('0') en clean si viene vacío.
    monto_sena = forms.DecimalField(
        required=False,
        min_value=Decimal('0'),
        label='Seña',
        widget=forms.TextInput(attrs={'inputmode': 'numeric', 'data-pf': '', 'class': _INP}),
    )

    class Meta:
        model = Pedido
        fields = [
            'canal', 'estado_logistico', 'cliente', 'nombre_comprador',
            'metodo_pago', 'moneda_pago', 'monto_sena',
            'telefono_envio', 'direccion_envio', 'localidad_envio',
            'requiere_envio', 'notas',
        ]
        labels = {
            'nombre_comprador': 'Minorista (rápido)',
            'telefono_envio': 'Teléfono',
            'direccion_envio': 'Dirección',
            'localidad_envio': 'Localidad / Partido',
        }
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 8, 'placeholder': 'Notas internas…', 'class': _INP + ' resize-none h-48'}),
            'direccion_envio': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Dirección de contacto o de envío…', 'class': _INP + ' resize-y'}),
            'nombre_comprador': forms.TextInput(attrs={'placeholder': 'Nombre del cliente final…', 'class': _INP}),
            'telefono_envio': forms.TextInput(attrs={'placeholder': 'Teléfono…', 'type': 'tel', 'class': _INP}),
            'localidad_envio': forms.TextInput(attrs={'placeholder': 'Localidad…', 'class': _INP}),
            'canal': forms.Select(attrs={'class': _SEL}),
            'estado_logistico': forms.Select(attrs={'class': _SEL}),
            'cliente': forms.Select(attrs={'class': _SEL}),
            'metodo_pago': forms.Select(attrs={'class': _SEL}),
            'moneda_pago': forms.Select(attrs={'class': _SEL}),
            'requiere_envio': forms.CheckboxInput(attrs={'class': 'h-4 w-4 rounded border-slate-300 text-indigo-600 cursor-pointer'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['metodo_pago'].queryset = MetodoPago.objects.filter(activo=True)
        self.fields['metodo_pago'].required = False
        self.fields['cliente'].required = False
        self.fields['metodo_pago'].empty_label = '— Sin método —'

    def clean_monto_sena(self):
        val = self.cleaned_data.get('monto_sena')
        return val if val is not None else Decimal('0')


class DetallePedidoForm(forms.ModelForm):
    class Meta:
        model = DetallePedido
        fields = ['unidad_fisica', 'precio_final_cobrado']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo mostrar unidades vendibles desde local:
        # - STOCK disponible (local) según criterio único
        # - o PERSONALIZADA (local) sin DetallePedido activo
        from produccion.models import q_stock_disponible_local
        q_personalizada_local = (
            Q(
                estado_produccion='PERSONALIZADA',
                is_deleted=False,
                deposito__isnull=True,
                pedido__isnull=True,
            )
            & (Q(detallepedido__isnull=True) | Q(detallepedido__is_deleted=True))
        )
        self.fields['unidad_fisica'].queryset = (
            UnidadFisica.objects
            .filter(q_stock_disponible_local() | q_personalizada_local)
            .select_related('modelo')
        )


class PagoPedidoForm(forms.ModelForm):
    class Meta:
        model = PagoPedido
        fields = ['monto', 'metodo_pago', 'notas']
        widgets = {
            'notas': forms.TextInput(attrs={'placeholder': 'Ej: Seña inicial, Saldo parcial...'}),
        }
