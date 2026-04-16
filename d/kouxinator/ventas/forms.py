from django import forms
from django.forms import inlineformset_factory
from .models import CanalVenta, EstadoPedido, Pedido, DetallePedido, Cliente, MetodoPago, EsquemaPrecioCanal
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


class PedidoForm(forms.ModelForm):
    class Meta:
        model = Pedido
        fields = ['canal', 'estado_logistico', 'cliente', 'notas']
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 3}),
        }


class DetallePedidoForm(forms.ModelForm):
    class Meta:
        model = DetallePedido
        fields = ['unidad_fisica', 'precio_final_cobrado']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo mostrar unidades en STOCK o PERSONALIZADA que NO tengan un DetallePedido activo
        unidades_con_detalle = DetallePedido.objects.filter(
            is_deleted=False
        ).values_list('unidad_fisica_id', flat=True)
        self.fields['unidad_fisica'].queryset = UnidadFisica.objects.filter(
            estado_produccion__in=['STOCK', 'PERSONALIZADA']
        ).exclude(
            id__in=unidades_con_detalle
        ).select_related('modelo')
