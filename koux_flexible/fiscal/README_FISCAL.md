# Módulo Fiscal — Koux Flexible

## Resumen

El módulo fiscal integra Koux Flexible con **ARCA** (ex-AFIP) para la emisión de comprobantes electrónicos (facturas, notas de crédito/débito), gestión del Libro IVA Digital, retenciones/percepciones, y presentaciones SIFERE para Convenio Multilateral.

---

## Arquitectura

```
fiscal/
├── arca/                   # Capa SOAP contra los Web Services de ARCA
│   ├── wsaa.py             # Autenticación WSAA (Token + Sign, cache 12hs)
│   └── wsfe.py             # Facturación Electrónica WSFE (CAE)
├── services/               # Lógica de negocio
│   ├── facturacion.py      # Orquestación: determinar tipo cbte → WSFE → guardar
│   ├── conciliacion.py     # Conciliación automática de retenciones
│   ├── vencimientos.py     # Calendario de vencimientos fiscales
│   └── notificaciones_fiscal.py  # Alertas de próximos vencimientos
├── exports/                # Generadores de archivos regulatorios
│   ├── libro_iva.py        # Libro IVA Digital (RG 4597) — TXT
│   └── sifere.py           # SIFERE CM + prorrateo IIBB por jurisdicción
├── importers/              # Parsers de archivos descargados de ARCA
│   ├── mis_retenciones.py  # CSV "Mis Retenciones"
│   └── sircreb.py          # CSV SIRCREB (retenciones bancarias)
├── fixtures/               # Datos iniciales
│   ├── alicuotas_iva.json  # 6 alícuotas IVA (0%, 2.5%, 5%, 10.5%, 21%, 27%)
│   └── jurisdicciones.json # 24 jurisdicciones COMARB
├── models.py               # 7 modelos + TokenWSAA
├── views.py                # Vistas (dashboard, CRUD, facturación, config)
├── urls.py                 # ~20 endpoints bajo /fiscal/
├── admin.py                # Registros Django Admin
└── tests.py                # ~96 tests unitarios
```

---

## Flujo de Facturación Electrónica

```
┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
│  Usuario  │────▶│ Vista    │────▶│Servicio  │────▶│  ARCA    │
│ (Facturar)│     │ Django   │     │facturación│    │  WSFE    │
└──────────┘     └──────────┘     └──────────┘     └──────────┘
                                        │                │
                                        │  1. WSAA Auth  │
                                        │───────────────▶│
                                        │  Token+Sign    │
                                        │◀───────────────│
                                        │                │
                                        │  2. Último Nro │
                                        │───────────────▶│
                                        │  CbteNro       │
                                        │◀───────────────│
                                        │                │
                                        │  3. FECAESolic │
                                        │───────────────▶│
                                        │  CAE + Vto     │
                                        │◀───────────────│
                                        │                │
                                   ┌────▼─────┐
                                   │Comprobante│
                                   │  Venta DB │
                                   └──────────┘
```

### Paso a paso

1. **Autenticación WSAA** (`fiscal/arca/wsaa.py`)
   - Genera un TRA (Ticket de Requerimiento de Acceso) en XML
   - Lo firma con PKCS#7 (CMS) usando el certificado `.pem` y la clave privada `.key`
   - Envía el CMS firmado al endpoint WSAA de ARCA vía SOAP (`LoginCms`)
   - Recibe Token + Sign, válidos por 12 horas
   - Se cachea en `TokenWSAA` para evitar llamadas innecesarias

2. **Determinar tipo de comprobante** (`fiscal/services/facturacion.py`)
   - Según condición IVA del emisor (en `ConfiguracionFiscal`) y del receptor:
     - **RI → RI/Mono**: Factura A (tipo 1) — discrimina IVA
     - **RI → CF/Exento/NR**: Factura B (tipo 6) — IVA incluido
     - **Mono → cualquiera**: Factura C (tipo 11) — sin IVA

3. **Obtener último número** (`FECompUltimoAutorizado`)
   - Consulta el último nro de comprobante autorizado para el tipo/punto de venta

4. **Solicitar CAE** (`FECAESolicitar`)
   - Envía los datos del comprobante (importes, IVA, receptor)
   - ARCA retorna: CAE, fecha de vencimiento, resultado (A=aprobado, R=rechazado)

5. **Persistir resultado**
   - Se guarda un `ComprobanteVenta` con todos los datos + respuesta cruda de ARCA

---

## Configuración Inicial

### 1. Obtener certificado digital

```bash
# 1. Generar clave privada RSA
openssl genrsa -out koux_flexible.key 2048

# 2. Generar CSR (Certificate Signing Request)
openssl req -new -key koux_flexible.key -out koux_flexible.csr -subj "/CN=koux_flexible/O=TU_RAZON_SOCIAL/C=AR"

# 3. Subir el CSR a ARCA:
#    https://auth.afip.gob.ar/contribuyente/ → Administración de Certificados
#    Descargar el .pem que te devuelve ARCA

# 4. Verificar el certificado
openssl x509 -in certificado.pem -text -noout
```

### 2. Cargar en Koux Flexible

1. Ir a **Ajustes → Gestión Fiscal → Configuración**
2. Completar:
   - **CUIT** (sin guiones, 11 dígitos)
   - **Razón Social**
   - **Condición IVA** (Responsable Inscripto o Monotributo)
   - **Punto de Venta** (el habilitado en ARCA para factura electrónica)
3. En la sección **Certificados ARCA**:
   - Pegar el contenido del archivo `.pem` (certificado)
   - Pegar el contenido del archivo `.key` (clave privada)
   - Activar **Modo Homologación** para pruebas
4. Guardar y presionar **"Probar Conexión ARCA"** para verificar

### 3. Modo Homologación vs Producción

| | Homologación | Producción |
|---|---|---|
| WSAA URL | `wsaahomo.afip.gov.ar` | `wsaa.afip.gov.ar` |
| WSFE URL | `wswhomo.afip.gov.ar` | `servicios1.afip.gov.ar` |
| Comprobantes | No son fiscalmente válidos | Tienen valor fiscal legal |
| Certificado | Puede ser de testing | Debe ser el de producción |

> **Importante:** En homologación se usan certificados de testing. Al pasar a producción, se necesita un certificado emitido para el CUIT real en el entorno de producción de ARCA.

---

## Modelos

| Modelo | Descripción |
|---|---|
| `ConfiguracionFiscal` | Singleton (pk=1). CUIT, cert/key PEM, punto de venta, condición IVA, CM |
| `TokenWSAA` | Cache de tokens WSAA. Un registro por servicio, TTL 12hs |
| `AlicuotaIVA` | Catálogo de alícuotas (fixture: 0%, 2.5%, 5%, 10.5%, 21%, 27%) |
| `Jurisdiccion` | Jurisdicción COMARB (fixture: 24 provincias). Alícuota IIBB por jurisdicción |
| `ComprobanteVenta` | Factura emitida. FK opcional a `ventas.Pedido`. CAE, resultado, response_raw |
| `ComprobanteCompra` | Factura recibida de proveedor. Genera crédito fiscal |
| `RetencionSufrida` | Retención/percepción sufrida. Origen: manual, SIRCREB, Mis Retenciones |
| `TopeMonotributo` | Topes anuales por categoría de Monotributo |

---

## Endpoints

### Configuración
| URL | Vista | Descripción |
|---|---|---|
| `/fiscal/configuracion/` | `configuracion` | Editar datos contribuyente, certificados, monotributo |
| `/fiscal/test-conexion/` | `test_conexion_arca` | POST — Probar auth WSAA (devuelve JSON) |

### Facturación
| URL | Vista | Descripción |
|---|---|---|
| `/fiscal/facturar/<pk>/` | `facturar_pedido_form` | Formulario para facturar un pedido |
| `/fiscal/facturar/<pk>/emitir/` | `facturar_pedido_view` | POST — Emite comprobante para un pedido |
| `/fiscal/facturar-manual/` | `facturar_manual_form` | Formulario para comprobante sin pedido |
| `/fiscal/facturar-manual/emitir/` | `facturar_manual_emitir` | POST — Emite comprobante manual |

### Listados
| URL | Vista | Descripción |
|---|---|---|
| `/fiscal/` | `dashboard` | Dashboard con resúmenes y alertas |
| `/fiscal/comprobantes-venta/` | `comprobantes_venta` | Listado facturas emitidas |
| `/fiscal/comprobantes-compra/` | `comprobantes_compra` | Listado facturas recibidas |
| `/fiscal/comprobantes-compra/crear/` | `comprobante_compra_crear` | Cargar factura de proveedor |
| `/fiscal/retenciones/` | `retenciones` | Listado retenciones sufridas |
| `/fiscal/retenciones/crear/` | `retencion_crear` | Cargar retención manual |
| `/fiscal/alicuotas/` | `alicuotas` | Catálogo alícuotas IVA |
| `/fiscal/jurisdicciones/` | `jurisdicciones` | Catálogo jurisdicciones CM |

### Exportaciones e Importaciones
| URL | Vista | Descripción |
|---|---|---|
| `/fiscal/libro-iva/` | `libro_iva` | Libro IVA Digital (RG 4597) — descarga TXT |
| `/fiscal/sifere/` | `sifere` | SIFERE CM — descarga TXT |
| `/fiscal/importar-retenciones/` | `importar_retenciones` | Importar CSV Mis Retenciones / SIRCREB |
| `/fiscal/conciliar/` | `conciliar_retenciones` | POST — Conciliación automática ret. ↔ compra |
| `/fiscal/marcar-aplicadas/` | `marcar_aplicadas` | POST — Marcar retenciones como aplicadas en DDJJ |

---

## Dependencias

```
zeep          # Cliente SOAP para WSAA/WSFE
cryptography  # Firma PKCS#7 (CMS) del TRA
requests      # Transporte HTTP para zeep
```

Instalar:
```bash
pip install zeep cryptography requests
```

---

## Integración con Ventas

El módulo fiscal se integra con `ventas.Pedido` de forma **opcional**:

- `ComprobanteVenta.pedido` es un `OneToOneField(null=True)` → no todo pedido se factura
- En la lista de pedidos (`/ventas/`) hay una columna **"Comprobante"**:
  - Si ya tiene comprobante → muestra el tipo + número + estado (verde=aprobado, rojo=rechazado)
  - Si no tiene → muestra botón **"Facturar"** que lleva a `/fiscal/facturar/<pk>/`
- En el detalle de pedido se ve el comprobante asociado (si existe)

---

## Tests

```bash
# Correr tests del módulo fiscal
python manage.py test fiscal --verbosity=1

# Test específico
python manage.py test fiscal.tests.FacturacionServiceTest
```

Los tests mockean todas las llamadas a ARCA (`zeep`, `wsaa`, `wsfe`) para correr sin conexión.

---

## Notas de Seguridad

- Los certificados (.pem) y claves privadas (.key) se almacenan en la base de datos como texto plano. En producción, considerar:
  - Usar variables de entorno o gestores de secretos (AWS Secrets Manager, Vault)
  - Cifrar la clave privada con una passphrase
  - Restringir acceso a la tabla `ConfiguracionFiscal` en la DB
- Todas las respuestas crudas de ARCA se guardan en `response_raw` (JSONField) para auditoría
- `simple_history` rastrea todos los cambios en los modelos fiscales
