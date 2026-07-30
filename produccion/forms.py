from decimal import Decimal

from django import forms
from django.db.models import Q
from .models import Taller, Modelo, UnidadFisica, Insumo, ModeloInsumo, TipoCambio, MovimientoInsumo, Proveedor, CompraProveedor, DetalleCompra, PagoProveedor, CostoFijo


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
            'woocommerce_product_id', 'woocommerce_sku',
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
    cantidad = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'inputmode': 'decimal', 'placeholder': '1', 'autocomplete': 'off'}),
    )

    class Meta:
        model = ModeloInsumo
        fields = ['insumo', 'cantidad']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['insumo'].queryset = Insumo.objects.all()
        # Permite filas vacías en el formset (p. ej. "Agregar insumo" sin completar aún).
        self.fields['insumo'].required = False
        self.fields['cantidad'].required = False

    @staticmethod
    def _parse_decimal_tolerante(value):
        """
        Acepta:
        - "1,5" y "1.5"
        - ",5" / ".5"  (interpreta 0,5)
        - "1.234,50" o "1,234.50" (toma el último separador como decimal y el otro como miles)
        """
        if value is None:
            return None
        if isinstance(value, Decimal):
            return value
        v = str(value).strip()
        if v == '':
            return None
        if v.startswith(',') or v.startswith('.'):
            v = '0' + v

        last_dot = v.rfind('.')
        last_comma = v.rfind(',')
        if last_dot != -1 and last_comma != -1:
            # El último separador define el decimal; el otro se toma como miles
            if last_comma > last_dot:
                v = v.replace('.', '').replace(',', '.')
            else:
                v = v.replace(',', '')
        else:
            v = v.replace(',', '.')

        try:
            dec = Decimal(v)
        except Exception:
            raise forms.ValidationError('Cantidad inválida. Usá un número, por ejemplo 0,5 o 1.25.')
        if dec <= 0:
            raise forms.ValidationError('La cantidad debe ser mayor a 0.')
        return dec

    def clean_cantidad(self):
        return self._parse_decimal_tolerante(self.cleaned_data.get('cantidad'))

    def clean(self):
        cleaned = super().clean()
        insumo = cleaned.get('insumo')
        cantidad = cleaned.get('cantidad')
        if not insumo:
            return cleaned
        if cantidad is None or cantidad == '':
            cleaned['cantidad'] = Decimal('1')
            return cleaned
        return cleaned


class ModeloCostosMasivosRowForm(forms.Form):
    modelo_pk = forms.IntegerField(widget=forms.HiddenInput)
    modelo_label = forms.CharField(required=False, widget=forms.HiddenInput)

    taller_corte = forms.ModelChoiceField(
        queryset=Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']),
        required=False,
        empty_label='—',
    )
    taller_confeccion = forms.ModelChoiceField(
        queryset=Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']),
        required=False,
        empty_label='—',
    )
    costo_corte = forms.CharField(required=False)
    costo_confeccion = forms.CharField(required=False)

    importar_de = forms.ModelChoiceField(
        queryset=Modelo.objects.none(),
        required=False,
        empty_label='— Sin importar —',
    )

    # JSON con lista de insumos editados en grilla:
    # [{"insumo_id": 123, "cantidad": "1.5"}, ...]
    insumos_json = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        self.import_queryset = kwargs.pop('import_queryset', None)
        super().__init__(*args, **kwargs)
        if self.import_queryset is not None:
            self.fields['importar_de'].queryset = self.import_queryset

        # Inputs “tipo excel”
        self.fields['costo_corte'].widget = forms.TextInput(attrs={'inputmode': 'decimal', 'placeholder': 'auto'})
        self.fields['costo_confeccion'].widget = forms.TextInput(attrs={'inputmode': 'decimal', 'placeholder': 'auto'})

    @staticmethod
    def _to_decimal_or_none(value):
        if value is None:
            return None
        if isinstance(value, str):
            v = value.strip()
            if v == '' or v.lower() == 'auto' or v == '—':
                return None
            v = v.replace('.', '').replace(',', '.') if v.count(',') == 1 and v.count('.') >= 1 else v.replace(',', '.')
            # Nota: el replace anterior intenta tolerar formatos tipo 1.234,50
            # Si el user escribe 1234.50, queda igual.
            try:
                return Decimal(v)
            except Exception:
                raise forms.ValidationError('Número inválido')
        try:
            return Decimal(str(value))
        except Exception:
            raise forms.ValidationError('Número inválido')

    def clean_costo_corte(self):
        return self._to_decimal_or_none(self.cleaned_data.get('costo_corte'))

    def clean_costo_confeccion(self):
        return self._to_decimal_or_none(self.cleaned_data.get('costo_confeccion'))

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


class CostoFijoForm(forms.ModelForm):
    class Meta:
        model = CostoFijo
        fields = [
            'empresa', 'servicio', 'monto', 'moneda', 'periodicidad',
            'fecha_inicio', 'fecha_fin', 'activo', 'factura', 'notas',
        ]
        widgets = {
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'type': 'date'}),
            'notas': forms.Textarea(attrs={'rows': 2}),
        }
