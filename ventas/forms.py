from django import forms
from django.forms import inlineformset_factory
from django.db.models import Q
from decimal import Decimal
from .models import CanalVenta, EstadoPedido, Pedido, DetallePedido, Cliente, MetodoPago, EsquemaPrecioCanal, PagoPedido
from .pedido_canal_cliente import canal_modo_cliente, cliente_mayorista_uruguay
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
_ROW_CTRL = 'w-full border border-slate-300 rounded-lg h-9 px-3 text-sm leading-snug focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none transition'
_ROW_SEL = _ROW_CTRL + ' bg-white'


class PedidoForm(forms.ModelForm):
    # PrecioFormatter convierte "0" a "" antes del submit, así que hacemos el campo
    # opcional y lo normalizamos a Decimal('0') en clean si viene vacío.
    monto_sena = forms.DecimalField(
        required=False,
        min_value=Decimal('0'),
        max_value=Decimal('9999999999999'),
        label='Seña',
        widget=forms.TextInput(attrs={'inputmode': 'numeric', 'data-pf': '', 'class': _INP}),
    )
    moneda_sena = forms.ChoiceField(
        required=False,
        choices=Pedido.MONEDA_CHOICES,
        label='Moneda seña',
        initial='ARS',
    )

    class Meta:
        model = Pedido
        fields = [
            'canal', 'cliente', 'nombre_comprador',
            'monto_sena', 'moneda_sena',
            'telefono_envio', 'email_envio', 'direccion_envio', 'localidad_envio',
            'requiere_envio', 'notas',
        ]
        labels = {
            'nombre_comprador': 'Nombre comprador',
            'telefono_envio': 'Teléfono',
            'email_envio': 'Email',
            'direccion_envio': 'Dirección',
            'localidad_envio': 'Localidad / Partido',
        }
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 8, 'placeholder': 'Notas internas…', 'class': _INP + ' resize-none h-48'}),
            'direccion_envio': forms.TextInput(attrs={'placeholder': 'Dirección…', 'class': _ROW_CTRL, 'id': 'id_direccion_cliente'}),
            'nombre_comprador': forms.TextInput(attrs={'placeholder': 'Nombre comprador…', 'class': _ROW_CTRL, 'id': 'id_nombre_comprador'}),
            'telefono_envio': forms.TextInput(attrs={'placeholder': 'Teléfono…', 'type': 'tel', 'class': _ROW_CTRL, 'id': 'id_telefono_cliente'}),
            'email_envio': forms.EmailInput(attrs={'placeholder': 'Email…', 'class': _ROW_CTRL, 'id': 'id_email_cliente'}),
            'localidad_envio': forms.TextInput(attrs={'placeholder': 'Localidad…', 'class': _ROW_CTRL, 'id': 'id_localidad_cliente'}),
            'canal': forms.Select(attrs={'class': _ROW_SEL, 'id': 'id_canal'}),
            'cliente': forms.Select(attrs={'class': _ROW_SEL, 'id': 'id_cliente'}),
            'requiere_envio': forms.CheckboxInput(attrs={'class': 'h-4 w-4 shrink-0 rounded border-slate-300 text-indigo-600 cursor-pointer'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cliente'].required = False
        self.fields['cliente'].empty_label = '— Mayorista —'
        self.fields['cliente'].queryset = Cliente.objects.filter(
            es_mayorista=True, is_deleted=False,
        ).order_by('nombre')

    def clean_monto_sena(self):
        val = self.cleaned_data.get('monto_sena')
        return val if val is not None else Decimal('0')

    def clean(self):
        cleaned = super().clean()
        canal = cleaned.get('canal')
        if not canal:
            return cleaned
        modo = canal_modo_cliente(canal.nombre)
        if modo == 'otro':
            cleaned['cliente'] = None
        elif modo == 'uruguay':
            ur = cliente_mayorista_uruguay()
            if ur:
                cleaned['cliente'] = ur
        return cleaned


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
        fields = ['monto', 'metodo_pago', 'moneda', 'notas']
        widgets = {
            'moneda': forms.Select(choices=Pedido.MONEDA_CHOICES),
            'notas': forms.TextInput(attrs={'placeholder': 'Ej: Seña inicial, Saldo parcial...'}),
        }
