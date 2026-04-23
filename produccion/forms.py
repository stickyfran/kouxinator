from decimal import Decimal

from django import forms
from django.db.models import Q
from .models import Taller, Modelo, UnidadFisica, Insumo, ModeloInsumo, TipoCambio, MovimientoInsumo, Proveedor, CompraProveedor, DetalleCompra, PagoProveedor


class TallerForm(forms.ModelForm):
    class Meta:
        model = Taller
        fields = ['nombre', 'tipo', 'contacto', 'direccion', 'precio_estandar_corte', 'precio_estandar_confeccion']


class ModeloForm(forms.ModelForm):
    class Meta:
        model = Modelo
        fields = [
            'nombre', 'color', 'genero', 'precio_lista', 'imagen', 'imagen_produccion',
            'taller_corte', 'costo_corte',
            'taller_confeccion', 'costo_confeccion',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['taller_corte'].queryset = Taller.objects.filter(tipo__in=['CORTE', 'AMBOS'])
        self.fields['taller_confeccion'].queryset = Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS'])
        self.fields['taller_corte'].required = False
        self.fields['taller_confeccion'].required = False
        self.fields['costo_corte'].required = False
        self.fields['costo_confeccion'].required = False


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ['nombre', 'telefono', 'email', 'direccion', 'moneda_cuenta', 'notas']
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 2}),
        }


class InsumoForm(forms.ModelForm):
    class Meta:
        model = Insumo
        fields = ['nombre', 'descripcion', 'unidad_medida', 'moneda', 'costo_unitario', 'proveedor', 'stock_minimo', 'imagen']
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['proveedor'].queryset = Proveedor.objects.all()
        self.fields['proveedor'].required = False
        self.fields['proveedor'].empty_label = '— Sin proveedor —'


class MovimientoInsumoForm(forms.ModelForm):
    class Meta:
        model = MovimientoInsumo
        fields = ['insumo', 'tipo', 'cantidad', 'notas']
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 2}),
        }


class ModeloInsumoForm(forms.ModelForm):
    class Meta:
        model = ModeloInsumo
        fields = ['insumo', 'cantidad']
        widgets = {
            'cantidad': forms.NumberInput(attrs={'step': '1', 'min': '0'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['insumo'].queryset = Insumo.objects.all()
        # Permite filas vacías en el formset (p. ej. "Agregar insumo" sin completar aún).
        self.fields['insumo'].required = False
        self.fields['cantidad'].required = False

    def clean(self):
        cleaned = super().clean()
        insumo = cleaned.get('insumo')
        cantidad = cleaned.get('cantidad')
        if not insumo:
            return cleaned
        if cantidad is None or cantidad == '':
            cleaned['cantidad'] = Decimal('1')
        return cleaned


class UnidadFisicaForm(forms.ModelForm):
    class Meta:
        model = UnidadFisica
        fields = [
            'modelo', 'estado_produccion',
            'taller_corte', 'costo_corte_real', 'pagado_corte', 'fecha_pago_corte',
            'taller_confeccion', 'costo_confeccion_real', 'pagado_confeccion', 'fecha_pago_confeccion',
            'es_personalizada', 'notas_medidas',
        ]
        widgets = {
            'notas_medidas': forms.Textarea(attrs={'rows': 3}),
            'fecha_pago_corte': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'fecha_pago_confeccion': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['taller_corte'].queryset = Taller.objects.filter(tipo__in=['CORTE', 'AMBOS'])
        self.fields['taller_confeccion'].queryset = Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS'])


class BulkUnidadForm(forms.Form):
    modelo = forms.ModelChoiceField(queryset=Modelo.objects.all(), label='Modelo')
    cantidad = forms.IntegerField(min_value=1, max_value=500, label='Cantidad', initial=1)
    estado_produccion = forms.ChoiceField(
        choices=[c for c in UnidadFisica.ESTADOS if c[0] not in ('VENDIDO',)],
        label='Estado inicial',
        initial='PENDIENTE',
    )
    taller_corte = forms.ModelChoiceField(
        queryset=Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']),
        required=False, label='Taller de corte'
    )
    taller_confeccion = forms.ModelChoiceField(
        queryset=Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']),
        required=False, label='Taller de confección'
    )


class CompraProveedorForm(forms.ModelForm):
    class Meta:
        model = CompraProveedor
        fields = ['notas']
        widgets = {
            'notas': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Notas del remito (opcional)'}),
        }


class DetalleCompraForm(forms.ModelForm):
    class Meta:
        model = DetalleCompra
        fields = ['insumo', 'cantidad', 'precio_unitario']

    def __init__(self, *args, **kwargs):
        proveedor = kwargs.pop('proveedor', None)
        super().__init__(*args, **kwargs)
        if proveedor:
            self.fields['insumo'].queryset = Insumo.objects.filter(
                Q(proveedor=proveedor) | Q(proveedor__isnull=True)
            )
        else:
            self.fields['insumo'].queryset = Insumo.objects.all()


class PagoProveedorForm(forms.ModelForm):
    class Meta:
        model = PagoProveedor
        fields = ['monto', 'moneda', 'tipo_cambio', 'metodo_pago', 'notas']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from ventas.models import MetodoPago
        self.fields['metodo_pago'].queryset = MetodoPago.objects.filter(activo=True)
        self.fields['metodo_pago'].required = False
        self.fields['metodo_pago'].empty_label = '— Método de pago —'
        self.fields['tipo_cambio'].required = False


class TipoCambioForm(forms.ModelForm):
    class Meta:
        model = TipoCambio
        fields = ['fecha', 'dolar_oficial', 'dolar_blue', 'ipc_mensual', 'ipc_acumulado', 'notas']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}),
            'notas': forms.Textarea(attrs={'rows': 2}),
        }
