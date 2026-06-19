# Roadmap: Sistema de Gestión Fiscal Autónomo — KOUX FLEXIBLE

> **Perfil tributario**: Responsable Inscripto · Convenio Multilateral (CABA + GBA)
> **Actividad**: Venta de indumentaria de cuero
> **Stack**: Django 6 / SQLite → PostgreSQL / Python 3.14
> **Objetivo**: Automatizar 100% de las tareas del contador: facturación electrónica, libros IVA, IIBB, retenciones y exportación a ARCA, AGIP y ARBA.

---

## Índice

1. [Fase 0 — Arquitectura de Datos](#fase-0--arquitectura-de-datos)
2. [Fase 1 — Integración ARCA (Facturación Electrónica)](#fase-1--integración-arca-facturación-electrónica)
3. [Fase 2 — Libro IVA Digital (RG 4597)](#fase-2--libro-iva-digital-rg-4597)
4. [Fase 3 — SIFERE / Convenio Multilateral](#fase-3--sifere--convenio-multilateral)
5. [Fase 4 — Mis Retenciones / SIRCREB](#fase-4--mis-retenciones--sircreb)
6. [Fase 5 — Dashboard de Control Fiscal](#fase-5--dashboard-de-control-fiscal)
7. [Fase 6 — Modo Monotributo (alternativo)](#fase-6--modo-monotributo-alternativo)
8. [Diagramas de Flujo](#diagramas-de-flujo)
9. [Dependencias y Librerías](#dependencias-y-librerías)
10. [Cronograma Estimado](#cronograma-estimado)

---

## Fase 0 — Arquitectura de Datos

### Objetivo
Diseñar los modelos de base de datos que soportan facturación, compras, jurisdicciones y retenciones. Separar la app fiscal del core de ventas/producción.

### Tareas

- [ ] Crear Django app `fiscal/`
- [ ] Migrar de SQLite a PostgreSQL (recomendado para concurrency y JSON fields)
- [ ] Definir modelos core (ver abajo)
- [ ] Crear fixtures con alícuotas IVA vigentes y códigos COMARB
- [ ] Agregar `ForeignKey` desde `Pedido` → `ComprobanteVenta`
- [ ] Escribir tests unitarios para validaciones fiscales

### Modelos

#### `ComprobanteVenta` (Factura emitida)
```python
class ComprobanteVenta(models.Model):
    class TipoComprobante(models.IntegerChoices):
        FACTURA_A = 1, 'Factura A'
        FACTURA_B = 6, 'Factura B'
        FACTURA_C = 11, 'Factura C'
        NOTA_CREDITO_A = 3, 'NC A'
        NOTA_CREDITO_B = 8, 'NC B'
        NOTA_CREDITO_C = 13, 'NC C'
        NOTA_DEBITO_A = 2, 'ND A'
        NOTA_DEBITO_B = 7, 'ND B'

    pedido = models.OneToOneField('ventas.Pedido', on_delete=models.PROTECT, related_name='comprobante')
    tipo = models.IntegerField(choices=TipoComprobante.choices)
    punto_venta = models.PositiveIntegerField()  # Ej: 00001
    numero = models.PositiveBigIntegerField()     # Nro secuencial ARCA
    fecha_emision = models.DateField()
    fecha_vto_pago = models.DateField(null=True, blank=True)

    # Cliente
    tipo_doc_receptor = models.IntegerField(default=80)  # 80=CUIT, 96=DNI, 99=consumidor final
    nro_doc_receptor = models.CharField(max_length=11)
    razon_social_receptor = models.CharField(max_length=200)
    condicion_iva_receptor = models.CharField(max_length=30)  # RI, Monotributo, CF, Exento

    # Montos
    neto_gravado = models.DecimalField(max_digits=12, decimal_places=2)
    neto_no_gravado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    exento = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_27 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_21 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_105 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_5 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_25 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    percepciones_iva = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    percepciones_iibb = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    percepciones_municipales = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    imp_internos = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    # ARCA response
    cae = models.CharField(max_length=14, blank=True)
    cae_vto = models.DateField(null=True, blank=True)
    resultado = models.CharField(max_length=1, blank=True)  # A=Aprobado, R=Rechazado
    obs_arca = models.TextField(blank=True)

    # Jurisdicción para IIBB
    jurisdiccion = models.ForeignKey('Jurisdiccion', on_delete=models.PROTECT, null=True)

    # Metadata
    anulado = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('tipo', 'punto_venta', 'numero')
        indexes = [
            models.Index(fields=['fecha_emision']),
            models.Index(fields=['cae']),
            models.Index(fields=['nro_doc_receptor']),
        ]
```

#### `ComprobanteCompra` (Factura recibida de proveedores)
```python
class ComprobanteCompra(models.Model):
    tipo = models.IntegerField()  # Mismo TipoComprobante
    punto_venta = models.PositiveIntegerField()
    numero = models.PositiveBigIntegerField()
    fecha_emision = models.DateField()
    fecha_contable = models.DateField()  # Período en que se computa

    # Proveedor
    cuit_emisor = models.CharField(max_length=11)
    razon_social_emisor = models.CharField(max_length=200)
    condicion_iva_emisor = models.CharField(max_length=30)

    # Montos (espejo de ComprobanteVenta)
    neto_gravado = models.DecimalField(max_digits=12, decimal_places=2)
    neto_no_gravado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    exento = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_27 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_21 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    iva_105 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    percepciones_iva = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    percepciones_iibb = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    retenciones_iva = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    retenciones_iibb = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    retenciones_ganancias = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    # Crédito fiscal computable
    credito_fiscal_computable = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('cuit_emisor', 'tipo', 'punto_venta', 'numero')
        indexes = [
            models.Index(fields=['fecha_emision']),
            models.Index(fields=['fecha_contable']),
            models.Index(fields=['cuit_emisor']),
        ]
```

#### `Jurisdiccion` (Códigos COMARB)
```python
class Jurisdiccion(models.Model):
    """Jurisdicciones de Convenio Multilateral según codificación COMARB."""
    codigo = models.PositiveSmallIntegerField(unique=True)  # 901=CABA, 902=Buenos Aires, etc.
    nombre = models.CharField(max_length=60)
    alicuota_iibb = models.DecimalField(max_digits=5, decimal_places=4)  # Ej: 0.0300 = 3%
    activa = models.BooleanField(default=True)  # Solo las jurisdicciones donde operamos

    # Datos de inscripción
    nro_inscripcion = models.CharField(max_length=30, blank=True)
    fecha_inicio_actividad = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"
```

**Fixture inicial (jurisdicciones operativas):**
```json
[
  {"codigo": 901, "nombre": "CABA", "alicuota_iibb": "0.0300"},
  {"codigo": 902, "nombre": "Buenos Aires", "alicuota_iibb": "0.0350"}
]
```

#### `AlicuotaIVA`
```python
class AlicuotaIVA(models.Model):
    """Catálogo de alícuotas IVA según codificación ARCA."""
    codigo_arca = models.IntegerField(unique=True)  # 5=21%, 4=10.5%, 6=27%, 3=0%, 8=5%, 9=2.5%
    descripcion = models.CharField(max_length=30)
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2)
    vigente = models.BooleanField(default=True)
```

**Fixture:**
| codigo_arca | descripcion | porcentaje |
|---|---|---|
| 3 | 0% | 0.00 |
| 4 | 10.5% | 10.50 |
| 5 | 21% | 21.00 |
| 6 | 27% | 27.00 |
| 8 | 5% | 5.00 |
| 9 | 2.5% | 2.50 |

#### `RetencionSufrida`
```python
class RetencionSufrida(models.Model):
    class TipoImpuesto(models.TextChoices):
        IVA = 'IVA', 'IVA'
        GANANCIAS = 'GANANCIAS', 'Ganancias'
        IIBB = 'IIBB', 'Ingresos Brutos'
        SUSS = 'SUSS', 'SUSS'

    class Origen(models.TextChoices):
        MANUAL = 'MANUAL', 'Carga manual'
        SIRCREB = 'SIRCREB', 'Importado SIRCREB'
        MIS_RETENCIONES = 'MIS_RET', 'Importado Mis Retenciones'

    fecha = models.DateField()
    tipo_impuesto = models.CharField(max_length=15, choices=TipoImpuesto.choices)
    regimen = models.CharField(max_length=10, blank=True)  # Código de régimen ARCA
    jurisdiccion = models.ForeignKey('Jurisdiccion', on_delete=models.SET_NULL, null=True, blank=True)

    # Agente
    cuit_agente = models.CharField(max_length=11)
    razon_social_agente = models.CharField(max_length=200)

    # Comprobante origen
    comprobante_tipo = models.IntegerField(null=True, blank=True)
    comprobante_nro = models.CharField(max_length=30, blank=True)

    monto = models.DecimalField(max_digits=12, decimal_places=2)
    origen = models.CharField(max_length=10, choices=Origen.choices, default='MANUAL')

    # Conciliación
    aplicada_ddjj = models.BooleanField(default=False)
    periodo_aplicacion = models.CharField(max_length=7, blank=True)  # YYYY-MM

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['fecha']),
            models.Index(fields=['tipo_impuesto']),
            models.Index(fields=['cuit_agente']),
        ]
```

#### `ConfiguracionFiscal` (Singleton)
```python
class ConfiguracionFiscal(models.Model):
    """Configuración global del módulo fiscal. Singleton."""
    cuit = models.CharField(max_length=11)
    razon_social = models.CharField(max_length=200)
    domicilio_fiscal = models.CharField(max_length=300)
    inicio_actividades = models.DateField()
    condicion_iva = models.CharField(max_length=30, default='Responsable Inscripto')

    # Certificados ARCA
    cert_pem = models.TextField(blank=True, help_text='Contenido del certificado .pem')
    key_pem = models.TextField(blank=True, help_text='Contenido de la clave privada .key')
    homologacion = models.BooleanField(default=True, help_text='True=Testing, False=Producción')

    # Punto de venta
    punto_venta_default = models.PositiveIntegerField(default=1)

    # Convenio Multilateral
    nro_inscripcion_cm = models.CharField(max_length=20, blank=True)
    coeficiente_unificado = models.DecimalField(max_digits=6, decimal_places=4, default=0)

    # Monotributo (si se alterna)
    es_monotributo = models.BooleanField(default=False)
    categoria_monotributo = models.CharField(max_length=5, blank=True)

    class Meta:
        verbose_name = 'Configuración Fiscal'
        verbose_name_plural = 'Configuración Fiscal'

    def save(self, *args, **kwargs):
        self.pk = 1  # Singleton
        super().save(*args, **kwargs)
```

### Diagrama ER simplificado

```
┌─────────────────┐     ┌──────────────────┐     ┌───────────────┐
│     Pedido       │────▶│ ComprobanteVenta │────▶│  Jurisdiccion │
│  (ventas app)    │  1:1│                  │ FK  │  (cod COMARB) │
└─────────────────┘     └──────────────────┘     └───────────────┘
                                                        ▲
┌──────────────────┐                                    │
│ ComprobanteCompra│                                    │
│  (proveedores)   │                              ┌─────┴─────────┐
└──────────────────┘                              │RetencionSufrida│
                                                  └───────────────┘
┌──────────────────┐     ┌──────────────────┐
│   AlicuotaIVA    │     │ConfiguracionFiscal│
│  (catálogo)      │     │   (singleton)     │
└──────────────────┘     └──────────────────┘
```

---

## Fase 1 — Integración ARCA (Facturación Electrónica)

### Objetivo
Emitir facturas A, B y C electrónicas desde Django, obtener CAE y almacenar la respuesta.

### Tareas

- [ ] Obtener certificado digital de ARCA (homologación primero, producción después)
- [ ] Generar CSR con OpenSSL y tramitar certificado en ARCA
- [ ] Instalar `pyafipws` o `django-afip` (ver comparativa abajo)
- [ ] Implementar módulo `fiscal/arca/wsaa.py` — autenticación WSAA
- [ ] Implementar módulo `fiscal/arca/wsfe.py` — facturación electrónica WSFE
- [ ] Crear servicio `fiscal/services/facturacion.py` que orqueste el flujo
- [ ] Integrar con `Pedido`: botón "Facturar" en `pedido_detail`
- [ ] Auto-seleccionar tipo comprobante según condición IVA del cliente
- [ ] Manejar errores ARCA (rechazos, observaciones, errores de conexión)
- [ ] Almacenar CAE y vencimiento en `ComprobanteVenta`
- [ ] Generar PDF de factura (template A4 con código QR de ARCA)
- [ ] Modo homologación completo antes de pasar a producción
- [ ] Tests con mock de ARCA (no depender del WS en CI)

### Comparativa de librerías

| Criterio | `pyafipws` | `django-afip` |
|---|---|---|
| Madurez | 15+ años, referencia en Argentina | Wrapper Django sobre pyafipws |
| Mantenimiento | Activo (Mariano Reingart) | Activo (community) |
| Django integration | Manual (servicios propios) | Modelos + Admin incluidos |
| Flexibilidad | Alta (bajo nivel) | Media (opinionated) |
| **Recomendación** | **✅ Usar pyafipws directo** | Útil si querés ORM listo |

### Flujo WSAA (Autenticación)

```
fiscal/arca/wsaa.py
├── generar_tra()         → XML de Ticket de Requerimiento de Acceso
├── firmar_tra(tra_xml)   → CMS firmado con cert+key
├── login_cms(cms)        → Llamada SOAP a WSAA → obtener Token + Sign
└── obtener_autorizacion()→ Cachear token (dura 12hs) en DB o cache
```

### Flujo WSFE (Facturación)

```
fiscal/arca/wsfe.py
├── ultimo_comprobante(tipo, pto_vta)  → FECompUltimoAutorizado
├── solicitar_cae(comprobante_data)    → FECAESolicitar
│   ├── Armar dict con IVA desglosado
│   ├── Tributos (percepciones IIBB si aplica)
│   └── Opcionales (CBU, etc.)
├── consultar_comprobante(tipo, pto_vta, nro) → FECompConsultar
└── parsear_respuesta(response)        → CAE, vto, observaciones
```

### Lógica de selección de comprobante

```
IF cliente.condicion_iva == 'Responsable Inscripto':
    tipo = FACTURA_A  (discrimina IVA)
ELIF cliente.condicion_iva == 'Monotributo':
    tipo = FACTURA_A  (discrimina IVA)
ELIF cliente.condicion_iva == 'Consumidor Final':
    IF total > $94.741 (RG 5616/2024, actualizar):
        tipo = FACTURA_B  (requiere datos)
    ELSE:
        tipo = FACTURA_B  (sin datos, "Consumidor Final")
ELIF cliente.condicion_iva == 'Exento':
    tipo = FACTURA_B
```

> **Nota**: Factura C es solo para Monotributo → se activa en [Fase 6](#fase-6--modo-monotributo-alternativo).

---

## Fase 2 — Libro IVA Digital (RG 4597)

### Objetivo
Generar los archivos TXT del Libro IVA Digital para importar en ARCA (reemplaza el F.2002).

### Tareas

- [ ] Implementar `fiscal/exports/libro_iva.py`
- [ ] Generar archivo de **Ventas** (REGINFO_CV_VENTAS_CBTE + REGINFO_CV_VENTAS_ALICUOTAS)
- [ ] Generar archivo de **Compras** (REGINFO_CV_COMPRAS_CBTE + REGINFO_CV_COMPRAS_ALICUOTAS)
- [ ] Validar formatos: campos fijos, padding con ceros/espacios, longitudes exactas
- [ ] UI: botón "Exportar Libro IVA" con selector de período (mes/año)
- [ ] Preview en pantalla antes de descargar
- [ ] Tests con datos reales de ejemplo y comparación byte a byte

### Estructura de archivos (RG 4597)

#### Ventas — Comprobantes (`REGINFO_CV_VENTAS_CBTE`)

| Campo | Pos | Long | Tipo | Ejemplo |
|---|---|---|---|---|
| Fecha comprobante | 1 | 8 | Numérico | 20260315 |
| Tipo comprobante | 9 | 3 | Numérico | 006 (Fac B) |
| Punto de venta | 12 | 5 | Numérico | 00001 |
| Nro comprobante desde | 17 | 20 | Numérico | 00000000000000000123 |
| Nro comprobante hasta | 37 | 20 | Numérico | 00000000000000000123 |
| Código documento receptor | 57 | 2 | Numérico | 80 (CUIT) |
| Nro documento receptor | 59 | 20 | Numérico | 20345678901 |
| Razón social receptor | 79 | 30 | Alfanum | GARCIA JUAN |
| Importe total | 109 | 15 | Numérico | 000000012100.00 |
| Importe neto no gravado | 124 | 15 | Numérico | 000000000000.00 |
| Percepción no categ. | 139 | 15 | Numérico | 000000000000.00 |
| Importe exento | 154 | 15 | Numérico | 000000000000.00 |
| Percepción IIBB | 169 | 15 | Numérico | 000000000000.00 |
| Percepción municipal | 184 | 15 | Numérico | 000000000000.00 |
| Impuestos internos | 199 | 15 | Numérico | 000000000000.00 |
| Moneda | 214 | 3 | Alfanum | PES |
| Tipo cambio | 217 | 10 | Numérico | 0001000000 |
| Cant. alícuotas IVA | 227 | 1 | Numérico | 1 |
| Código operación | 228 | 1 | Alfanum | (espacio) |
| Otros tributos | 229 | 15 | Numérico | 000000000000.00 |
| Fecha vto pago | 244 | 8 | Numérico | 00000000 |

#### Ventas — Alícuotas (`REGINFO_CV_VENTAS_ALICUOTAS`)

| Campo | Pos | Long | Tipo |
|---|---|---|---|
| Tipo comprobante | 1 | 3 | Numérico |
| Punto de venta | 4 | 5 | Numérico |
| Nro comprobante | 9 | 20 | Numérico |
| Importe neto gravado | 29 | 15 | Numérico |
| Alícuota IVA (código) | 44 | 4 | Numérico |
| Impuesto liquidado | 48 | 15 | Numérico |

### Generador (pseudocódigo)

```python
def generar_libro_iva_ventas(periodo: str) -> tuple[str, str]:
    """Retorna (txt_comprobantes, txt_alicuotas) para el periodo YYYY-MM."""
    comprobantes = ComprobanteVenta.objects.filter(
        fecha_emision__year=int(periodo[:4]),
        fecha_emision__month=int(periodo[5:]),
    ).order_by('fecha_emision', 'tipo', 'numero')

    lineas_cbte = []
    lineas_alic = []

    for c in comprobantes:
        lineas_cbte.append(
            f"{c.fecha_emision:%Y%m%d}"
            f"{c.tipo:03d}"
            f"{c.punto_venta:05d}"
            f"{c.numero:020d}"
            # ... padding según especificación RG 4597
        )
        # Una línea por cada alícuota presente
        for campo_iva, codigo in [(c.iva_21, 5), (c.iva_105, 4), (c.iva_27, 6)]:
            if campo_iva > 0:
                neto = campo_iva / (Decimal(str(PORCENTAJES[codigo])) / 100)
                lineas_alic.append(
                    f"{c.tipo:03d}"
                    f"{c.punto_venta:05d}"
                    f"{c.numero:020d}"
                    f"{neto:015.2f}"
                    f"{codigo:04d}"
                    f"{campo_iva:015.2f}"
                )

    return '\n'.join(lineas_cbte), '\n'.join(lineas_alic)
```

---

## Fase 3 — SIFERE / Convenio Multilateral

### Objetivo
Calcular el prorrateo de IIBB entre CABA y Buenos Aires, y generar el archivo de importación para SIFERE Web.

### Tareas

- [ ] Implementar `fiscal/iibb/prorrateo.py` — algoritmo de coeficiente unificado
- [ ] Implementar `fiscal/exports/sifere.py` — generador de archivo .txt SIFERE
- [ ] Cargar coeficientes del último CM05 (actualización anual)
- [ ] UI: vista mensual con breakdown por jurisdicción
- [ ] Generar DDJJ CM03 (anticipo mensual) y CM04 (anual)
- [ ] Conciliar retenciones/percepciones IIBB sufridas como pago a cuenta
- [ ] Tests con escenarios de prorrateo

### Algoritmo de Prorrateo (Régimen General - Art. 2 CM)

```
Para cada jurisdicción activa:
    Ingresos_j = Σ ventas del período con jurisdiccion.codigo == j
    Ingresos_total = Σ todas las ventas del período

    Coef_ingresos_j = Ingresos_j / Ingresos_total  (50%)
    Coef_gastos_j = Gastos_j / Gastos_total          (50%)  ← del CM05 anual

    Coef_unificado_j = (Coef_ingresos_j + Coef_gastos_j) / 2

    Base_imponible_j = Ingresos_total × Coef_unificado_j
    Impuesto_j = Base_imponible_j × Alicuota_j

    Pago_a_cuenta_j = Retenciones_IIBB_j + Percepciones_IIBB_j
    Saldo_j = Impuesto_j - Pago_a_cuenta_j
```

> **Simplificación vigente**: Si operás solo en CABA y GBA, el prorrateo es directo:
> - CABA (901): facturación a clientes con domicilio CABA
> - GBA (902): facturación a clientes con domicilio provincia de Buenos Aires
> - El coeficiente surge de la proporción de ingresos atribuidos a cada una.

### Formato archivo SIFERE (importación retenciones/percepciones)

| Campo | Long | Tipo | Descripción |
|---|---|---|---|
| CUIT agente | 11 | Num | Sin guiones |
| Fecha retención | 10 | dd/mm/yyyy | |
| Nro sucursal | 4 | Num | Punto de venta |
| Nro constancia | 16 | Alfanum | |
| Tipo comprobante | 1 | Alfanum | F, R, D, C, etc. |
| Letra comprobante | 1 | Alfanum | A, B, C |
| Nro comprobante | 20 | Alfanum | |
| Importe retenido | 11 | Num (2 dec) | |
| Jurisdicción | 3 | Num | Código COMARB |
| Tipo retención | 1 | Alfanum | R=Retención, P=Percepción |

### Generador (pseudocódigo)

```python
def generar_sifere(periodo: str) -> str:
    """Genera archivo de importación SIFERE para el período YYYY-MM."""
    retenciones = RetencionSufrida.objects.filter(
        tipo_impuesto='IIBB',
        fecha__year=int(periodo[:4]),
        fecha__month=int(periodo[5:]),
    ).select_related('jurisdiccion')

    lineas = []
    for r in retenciones:
        lineas.append(
            f"{r.cuit_agente:>11}"
            f"{r.fecha:%d/%m/%Y}"
            f"{'0001':>4}"
            f"{r.comprobante_nro:<16}"
            f"{'F'}"
            f"{'A'}"
            f"{r.comprobante_nro:<20}"
            f"{r.monto:011.2f}"
            f"{r.jurisdiccion.codigo:03d}"
            f"{'R'}"
        )
    return '\n'.join(lineas)
```

---

## Fase 4 — Mis Retenciones / SIRCREB

### Objetivo
Automatizar la importación de retenciones y percepciones sufridas desde ARCA ("Mis Retenciones") y SIRCREB (bancarias de IIBB).

### Tareas

- [ ] Implementar `fiscal/importers/mis_retenciones.py` — parseo de CSV/Excel de ARCA
- [ ] Implementar `fiscal/importers/sircreb.py` — parseo de archivo SIRCREB
- [ ] UI: vista de upload con drag & drop
- [ ] Detección de duplicados (por CUIT agente + fecha + monto + comprobante)
- [ ] Conciliación automática con `ComprobanteCompra` (match por CUIT + fecha)
- [ ] Vista de conciliación: retenciones sin comprobante asociado (pendientes)
- [ ] Opción futura: scraper de ARCA (Selenium/Playwright) para descarga automática
- [ ] Tests con archivos reales anonimizados

### Formato "Mis Retenciones" (CSV de ARCA)

```
Impuesto;Régimen;Tipo Doc;CUIT Agente;Denominación;Fecha Ret/Perc;
Comprobante;Monto Ret/Perc
```

Campos relevantes:
- **Impuesto**: 767 (IVA), 217 (Ganancias), 218/219 (SUSS)
- **Régimen**: código numérico
- **Monto**: separador decimal coma

### Formato SIRCREB (retenciones bancarias IIBB)

```
CUIT;Fecha;Tipo;Importe;Jurisdicción
```

- Proviene de extracto bancario → se descarga como Excel/CSV desde SIRCREB
- Cada fila es una retención/percepción bancaria de IIBB
- La jurisdicción viene codificada en COMARB

### Procesador (pseudocódigo)

```python
def importar_mis_retenciones(archivo) -> dict:
    """Importa CSV de 'Mis Retenciones' ARCA. Retorna estadísticas."""
    reader = csv.DictReader(archivo, delimiter=';')
    stats = {'nuevas': 0, 'duplicadas': 0, 'errores': 0}

    for row in reader:
        cuit = row['CUIT Agente'].replace('-', '')
        fecha = parse_date(row['Fecha Ret/Perc'])
        monto = Decimal(row['Monto Ret/Perc'].replace(',', '.'))

        tipo = mapear_impuesto(row['Impuesto'])  # 767→IVA, 217→GAN, etc.

        existe = RetencionSufrida.objects.filter(
            cuit_agente=cuit, fecha=fecha, monto=monto, tipo_impuesto=tipo
        ).exists()

        if existe:
            stats['duplicadas'] += 1
            continue

        RetencionSufrida.objects.create(
            fecha=fecha,
            tipo_impuesto=tipo,
            regimen=row['Régimen'],
            cuit_agente=cuit,
            razon_social_agente=row['Denominación'],
            comprobante_nro=row['Comprobante'],
            monto=monto,
            origen='MIS_RET',
        )
        stats['nuevas'] += 1

    return stats
```

---

## Fase 5 — Dashboard de Control Fiscal

### Objetivo
Centralizar la visibilidad fiscal: IVA a pagar, IIBB por jurisdicción, vencimientos y alertas.

### Tareas

- [ ] Vista `fiscal/views/dashboard.py`
- [ ] Card: **Posición IVA del mes** (Débito fiscal - Crédito fiscal - Retenciones IVA)
- [ ] Card: **IIBB por jurisdicción** (tabla con base, impuesto, pagos a cuenta, saldo)
- [ ] Card: **Retenciones sin conciliar** (pendientes de match)
- [ ] Card: **Vencimientos próximos** (calendario con fechas de IVA, IIBB, CM)
- [ ] Card: **Alertas de Monotributo** (si aplica — ver Fase 6)
- [ ] Widget: **Proyección IVA técnico** (estimación de saldo a fin de mes basado en tendencia)
- [ ] Export: Descarga rápida de TXT de Libro IVA y SIFERE desde el dashboard
- [ ] Notificaciones push (reutilizar app `notificaciones/` existente)

### Calendario de vencimientos (RI + CM)

| Impuesto | Período | Vencimiento | Formulario |
|---|---|---|---|
| IVA (DDJJ mensual) | Mes anterior | Según terminación CUIT (día 18-22) | F.2002 / Libro IVA Digital |
| IIBB CABA (AGIP) | Mes anterior | Según terminación CUIT (día 13-17) | VyP web |
| IIBB Bs.As. (ARBA) | Mes anterior | Según terminación CUIT (día 13-17) | DDJJ web |
| CM (SIFERE) | Mes anterior | Según terminación CUIT (día 15-19) | SI 6 / SIFERE Web |
| Retenciones sufridas consulta | Bimestral | — | Mis Retenciones |

### Alertas automáticas propuestas

```python
ALERTAS_FISCAL = [
    {
        'nombre': 'IVA Vencimiento',
        'condicion': 'Faltan menos de 5 días para vto IVA y no se generó Libro IVA',
        'severidad': 'URGENTE',
    },
    {
        'nombre': 'Retenciones sin conciliar',
        'condicion': 'Hay > 10 retenciones sufridas sin comprobante asociado',
        'severidad': 'MEDIA',
    },
    {
        'nombre': 'Factura sin CAE',
        'condicion': 'Existe ComprobanteVenta con cae="" y más de 24hs',
        'severidad': 'ALTA',
    },
    {
        'nombre': 'Límite exclusión Monotributo',
        'condicion': 'Facturación acumulada 12 meses > 80% del tope de categoría',
        'severidad': 'ALTA',
    },
]
```

---

## Fase 6 — Modo Monotributo (alternativo)

### Objetivo
Permitir alternar el sistema entre Responsable Inscripto y Monotributo sin cambiar el código, solo la configuración.

### Tareas

- [ ] Toggle en `ConfiguracionFiscal.es_monotributo`
- [ ] Si Monotributo: emitir solo Factura C (tipo 11)
- [ ] Deshabilitar cálculo de IVA (no hay débito/crédito fiscal)
- [ ] Deshabilitar Libro IVA Digital (no aplica)
- [ ] Mantener IIBB y Convenio Multilateral (aplica igual)
- [ ] Alerta de facturación acumulada vs. tope de categoría vigente
- [ ] Vista comparativa: "¿Me conviene ser RI o Monotributo?"

### Topes Monotributo (vigentes al momento de implementar — actualizar)

| Categoría | Tope facturación anual (servicios) | Tope facturación anual (venta de cosas muebles) |
|---|---|---|
| A | $7.813.063,45 | $7.813.063,45 |
| B | $11.447.046,44 | $11.447.046,44 |
| C | $16.050.091,57 | $16.050.091,57 |
| D | $19.926.340,10 | $19.926.340,10 |
| E | $23.439.190,34 | $23.439.190,34 |
| F | $29.374.695,90 | $29.374.695,90 |
| G | $35.128.502,31 | $35.128.502,31 |
| H | $43.534.435,53 | $53.267.091,90 |
| I | — | $59.657.887,55 |
| J | — | $68.318.880,47 |
| K | — | $75.286.764,44 |

> **Importante**: Estos topes se actualizan semestralmente por resolución. Mantener una tabla `TopesMonotributo` con vigencias.

---

## Diagramas de Flujo

### Flujo completo: Venta → Factura → Libro IVA → SIFERE

```mermaid
sequenceDiagram
    participant U as Usuario
    participant DJ as Django (Koux Flexible)
    participant ARCA as ARCA (ex-AFIP)
    participant FS as Filesystem (.txt)
    participant SI as SIFERE Web
    participant AG as AGIP / ARBA

    Note over U,AG: Fase 1 — Facturación
    U->>DJ: Confirma pedido → clic "Facturar"
    DJ->>DJ: Determina tipo comprobante (A/B/C)
    DJ->>DJ: Calcula neto + IVA desglosado
    DJ->>ARCA: WSAA → obtener Token+Sign
    ARCA-->>DJ: Token válido 12hs
    DJ->>ARCA: WSFE → FECAESolicitar(factura)
    ARCA-->>DJ: CAE + Vencimiento
    DJ->>DJ: Guarda ComprobanteVenta con CAE
    DJ-->>U: Factura PDF con QR

    Note over U,AG: Fase 2 — Libro IVA Digital (fin de mes)
    U->>DJ: Dashboard → "Exportar Libro IVA" (período)
    DJ->>DJ: Query ComprobanteVenta + ComprobanteCompra del mes
    DJ->>DJ: Genera REGINFO_CV_VENTAS_CBTE.txt
    DJ->>DJ: Genera REGINFO_CV_VENTAS_ALIC.txt
    DJ->>DJ: Genera REGINFO_CV_COMPRAS_CBTE.txt
    DJ->>DJ: Genera REGINFO_CV_COMPRAS_ALIC.txt
    DJ->>FS: Descarga ZIP con 4 archivos
    FS-->>U: 📦 libro_iva_2026_03.zip
    U->>ARCA: Sube archivos en "Libro IVA Digital"

    Note over U,AG: Fase 3 — SIFERE (IIBB CM)
    U->>DJ: Dashboard → "Exportar SIFERE" (período)
    DJ->>DJ: Prorrateo ingresos CABA (901) vs GBA (902)
    DJ->>DJ: Calcula impuesto por jurisdicción
    DJ->>DJ: Descuenta retenciones IIBB sufridas
    DJ->>FS: Genera archivo importación SIFERE
    FS-->>U: 📄 sifere_2026_03.txt
    U->>SI: Importa archivo en SIFERE Web → DDJJ CM03

    Note over U,AG: Fase 4 — Retenciones
    U->>ARCA: Descarga CSV "Mis Retenciones"
    U->>DJ: Upload CSV
    DJ->>DJ: Parseo + deduplicación
    DJ->>DJ: Crea RetencionSufrida (origen=MIS_RET)
    DJ->>DJ: Match automático con ComprobanteCompra
    DJ-->>U: "15 nuevas, 3 duplicadas, 0 errores"
```

### Flujo de decisión: Tipo de Comprobante

```mermaid
flowchart TD
    A[Nuevo Pedido a facturar] --> B{¿ConfigFiscal.es_monotributo?}
    B -->|Sí| C[Factura C - tipo 11]
    B -->|No| D{¿Condición IVA del cliente?}
    D -->|RI o Monotributo| E[Factura A - tipo 1]
    D -->|Consumidor Final| F[Factura B - tipo 6]
    D -->|Exento| F
    E --> G[Discriminar IVA en comprobante]
    F --> H[IVA incluido en total]
    C --> I[Sin IVA - monto total único]
    G --> J[Enviar a WSFE]
    H --> J
    I --> J
    J --> K{¿CAE obtenido?}
    K -->|Sí| L[Guardar + PDF]
    K -->|No| M[Guardar error + reintentar]
```

### Flujo mensual del contribuyente

```mermaid
flowchart LR
    subgraph DIA_1_AL_10["Días 1-10 del mes"]
        A1[Importar retenciones SIRCREB] --> A2[Importar Mis Retenciones CSV]
        A2 --> A3[Conciliar con compras]
        A3 --> A4[Cargar compras del mes]
    end

    subgraph DIA_10_AL_15["Días 10-15"]
        B1[Generar Libro IVA Digital TXT] --> B2[Preview y validar]
        B2 --> B3[Subir a ARCA]
        B3 --> B4[Presentar F.2002 IVA]
    end

    subgraph DIA_15_AL_20["Días 15-20"]
        C1[Calcular prorrateo IIBB] --> C2[Generar archivo SIFERE]
        C2 --> C3[Subir a SIFERE Web]
        C3 --> C4[Pagar boletas IIBB CABA + GBA]
    end

    DIA_1_AL_10 --> DIA_10_AL_15 --> DIA_15_AL_20
```

---

## Dependencias y Librerías

| Librería | Uso | Instalación |
|---|---|---|
| `pyafipws` | WSAA + WSFE + validaciones | `pip install pyafipws` |
| `M2Crypto` o `cryptography` | Firma digital del TRA | `pip install cryptography` |
| `qrcode` | QR para factura PDF | `pip install qrcode[pil]` |
| `weasyprint` o `xhtml2pdf` | Generación PDF de factura | `pip install weasyprint` |
| `openpyxl` | Lectura de Excel (Mis Retenciones) | `pip install openpyxl` |
| `python-dateutil` | Parseo flexible de fechas | `pip install python-dateutil` |

Agregar a `requirements.txt`:
```
pyafipws>=3.0
cryptography>=42.0
qrcode[pil]>=7.0
weasyprint>=62.0
openpyxl>=3.1
python-dateutil>=2.9
```

---

## Cronograma Estimado

| Fase | Duración estimada | Prioridad | Dependencia |
|---|---|---|---|
| **Fase 0** — Modelos + migrations | 1 semana | 🔴 Crítica | — |
| **Fase 1** — ARCA (WSAA + WSFE) | 2-3 semanas | 🔴 Crítica | Fase 0 + certificado digital |
| **Fase 2** — Libro IVA Digital | 1 semana | 🔴 Crítica | Fase 0 |
| **Fase 3** — SIFERE | 1 semana | 🟡 Alta | Fase 0 |
| **Fase 4** — Mis Retenciones | 1 semana | 🟡 Alta | Fase 0 |
| **Fase 5** — Dashboard | 1 semana | 🟢 Media | Fases 1-4 |
| **Fase 6** — Modo Monotributo | 3 días | 🔵 Baja | Fase 1 |

**Total estimado**: 7-9 semanas de desarrollo.

### Orden de ejecución recomendado

```
Fase 0 ──┬──▶ Fase 1 (ARCA) ──▶ Fase 6 (Monotributo)
         ├──▶ Fase 2 (Libro IVA) ─┐
         ├──▶ Fase 3 (SIFERE)    ├──▶ Fase 5 (Dashboard)
         └──▶ Fase 4 (Retenciones)┘
```

---

## Consideraciones Finales

### Seguridad
- **Certificados PEM/KEY**: Nunca en repo Git. Usar variables de entorno o Django `SECRET_KEY`-style storage.
- **Homologación**: Testear TODO en entorno homologación de ARCA antes de producción.
- **Backup**: Antes de cada presentación fiscal, respaldar `db.sqlite3`.

### Escalabilidad
- Migrar a **PostgreSQL** antes de producción fiscal (transacciones ACID, JSON fields para respuestas ARCA).
- Considerar **Celery** para tareas async (generación de PDFs, llamadas a ARCA).

### Compliance
- Mantener tabla de topes y alícuotas actualizada semestralmente.
- Guardar todas las respuestas RAW de ARCA (XML/JSON) para auditoría.
- Conservar comprobantes electrónicos 10 años (requisito ARCA).

### Testing
- Cada módulo de exportación necesita tests de regresión con archivos de referencia.
- Usar `unittest.mock` para simular respuestas de ARCA en CI.
- Validar TXT generados con las herramientas de validación de ARCA y SIFERE.
