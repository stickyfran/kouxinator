# Diagnóstico: Lentitud Intermitente en Modo Local (HTTPS)

## Resumen Ejecutivo

El problema NO está en la lógica SSL en sí — los certificados se generan correctamente y la CA se instala bien. La causa raíz es una **combinación de tres factores** que se amplifican mutuamente:

1. **Servidor Werkzeug single-threaded** (maneja 1 request a la vez)
2. **Tormentas de expiración de caché** (cada 30s se ejecutan 6+ queries pesadas)
3. **SQLite con bloqueo de escritura** (un write bloquea todos los reads) — **solo afecta entorno local**

El síntoma `ERR_TIMEOUT` aparece cuando el navegador abre múltiples conexiones HTTPS simultáneas y el servidor single-threaded no puede atenderlas a tiempo.

> **Nota sobre entornos**: En producción usan MariaDB/MySQL (sin problemas de concurrencia). Las soluciones de las Fases 1 y 2 aplican a **ambos entornos**. La Fase 3 (SQLite) es **solo para entorno de pruebas local**.

---

## Hallazgos Detallados

### 1. Servidor Single-Threaded — RAIZ DEL PROBLEMA

**Archivo**: [`run_https.py:152-159`](run_https.py:152)

```python
run_simple(
    "0.0.0.0", 8000, application,
    use_reloader=False,
    use_debugger=True,       # ← overhead adicional
    ssl_context=ssl_context,
)
```

Werkzeug `run_simple` es **single-threaded por diseño**. Con `use_debugger=True`, cada request pasa por el debugger de Werkzeug. Cuando el navegador carga una página:
- Abre **6 conexiones TCP simultáneas** (límite típico por dominio en Chrome)
- Cada conexión hace un **TLS handshake completo**
- Las 6 requests se **encolan secuencialmente**
- Si la request #1 tarda 3s (cache miss + queries), las otras 5 esperan en fila
- Las que esperan demasiado → `ERR_TIMEOUT`

### 2. Tormentas de Expiración de Caché — DISPARADOR

**Archivo**: [`koux_flexible/context_processors.py`](koux_flexible/context_processors.py)

Cada request autenticado ejecuta estos context processors:

| Context Processor | Cache TTL | Queries en cache miss | Línea |
|---|---|---|---|
| `notificaciones_context` | 60s | 1 query | [`notificaciones/context_processors.py:11-20`](notificaciones/context_processors.py:11) |
| `user_role_context` | per-request | 1-2 queries | [`koux_flexible/context_processors.py:33-41`](koux_flexible/context_processors.py:33) |
| `talleres_context` | 60s | 1 query | [`koux_flexible/context_processors.py:62-65`](koux_flexible/context_processors.py:62) |
| `branding_context` | **SIN CACHE** ⚠️ | **1 query cada request** | [`koux_flexible/context_processors.py:202-214`](koux_flexible/context_processors.py:202) |
| `nav_badges_context` | 30s | **6 queries** 🔴 | [`koux_flexible/context_processors.py:96-188`](koux_flexible/context_processors.py:96) |

**Problema crítico**: Cuando `nav_badges_context` expira (cada 30s), la siguiente request dispara **6 queries** que incluyen:
- `Pedido.objects.filter(...)` con Q filters complejos + select_related (línea 123-131)
- `Pedido.objects.filter(...).count()` (línea 143)
- `UnidadFisica.objects.filter(estado='CORTE')...` + select_related (línea 145-149)
- `UnidadFisica.objects.filter(estado='CORTE').count()` (línea 181)
- `UnidadFisica.objects.filter(estado='CONFECCION')...` + select_related (línea 162-166)
- `UnidadFisica.objects.filter(estado='CONFECCION').count()` (línea 183)

Si además coincide que `talleres_context` (60s) y `notificaciones_context` (60s) expiran en la misma request, se suman **2-3 queries más**.

**Además**: `branding_context` (línea 202-214) **no tiene caché** y consulta `ConfiguracionSistema.get_solo()` en CADA request.

### 3. SQLite — Bloqueo de Escritura (⚠️ solo entorno local)

En el entorno de pruebas local se usa SQLite, que permite **múltiples lectores pero un solo escritor**. Si una request hace un write:
- Guardado de sesión (`cached_db` backend → escribe en DB)
- Registro de auditoría
- Cualquier POST que modifique datos

...el write bloquea TODAS las lecturas subsiguientes hasta que termine. En un servidor single-threaded esto es menos problemático (no hay concurrencia real), pero el **bloqueo del archivo SQLite** igual existe y puede causar `database is locked` si dos requests intentan acceder simultáneamente (el navegador abre múltiples conexiones).

> **En producción** usan MariaDB/MySQL con `CONN_MAX_AGE=600` y `CONN_HEALTH_CHECKS=True` — esto maneja concurrencia correctamente, por lo que el factor SQLite **no aplica en producción**.

### 4. SSL — Funciona Correctamente

**Archivos revisados**:
- [`generate_ssl_cert.py`](generate_ssl_cert.py) — genera la cadena CA + servidor correctamente
- [`run_https.py`](run_https.py) — lógica de resolución de certificados correcta
- [`trust_ca.py`](trust_ca.py) — importación a Windows Trusted Root funcional
- Bandera [`.ca_trusted`](ssl/.ca_trusted) existe → ya se ejecutó la confianza

**Puntos de fricción menores**:
- [`generate_ssl_cert.py:40-50`](generate_ssl_cert.py:40): `get_lan_ip()` hace un socket a `8.8.8.8:80` con timeout 1s — solo en generación inicial
- [`run_https.py:108-112`](run_https.py:108): `certutil -addstore Root` con timeout 10s — solo primera ejecución (ya pasó)
- TLS handshake con self-signed certs: el navegador puede intentar OCSP/CRL checks que fallen silenciosamente

**Conclusión SSL**: No es la causa de la lentitud intermitente. Los certificados están bien generados y son válidos.

### 5. Signals — Operaciones en Background

**Archivo**: [`produccion/signals.py`](produccion/signals.py)

Los signals `post_save` de `UnidadFisica` (línea 59-102) ejecutan lógica que incluye:
- Importación lazy de `generar_remito_para_taller` (línea 73-75)
- Queries para verificar fechas y generar remitos

Estas operaciones ocurren durante saves, no durante reads normales, pero contribuyen a la contención de escritura en SQLite.

---

## Plan de Acción

**Leyenda**: 🌐 = aplica a ambos entornos | 🏠 = solo entorno local

### Fase 1: Correcciones de Context Processors 🌐 (bajo riesgo, alto impacto)

Estas optimizaciones benefician tanto el entorno local como producción, ya que reducen queries innecesarias en cada request.

#### 1.1 Cachear `branding_context`
**Archivo**: [`koux_flexible/context_processors.py:202-214`](koux_flexible/context_processors.py:202)

Agregar caché de 300s (igual que la versión en `koux_flexible/koux_flexible/context_processors.py:79-90` que ya lo tiene):
```python
def branding_context(request):
    data = cache.get('branding_config')
    if data is None:
        config = ConfiguracionSistema.get_solo()
        data = {
            'app_name': config.nombre_app or 'Koux Flexible',
            'app_logo_url': config.logo.url if config.logo else '',
            'app_favicon_url': config.favicon.url if config.favicon else '',
        }
        cache.set('branding_config', data, 300)
    return data
```

#### 1.2 Aumentar TTL de `nav_badges_context` de 30s a 60s
**Archivo**: [`koux_flexible/context_processors.py:186`](koux_flexible/context_processors.py:186)

Cambiar `cache.set('nav_badges', cached, 30)` → `cache.set('nav_badges', cached, 60)`

#### 1.3 Reducir queries en `nav_badges_context`
**Archivo**: [`koux_flexible/context_processors.py:96-188`](koux_flexible/context_processors.py:96)

Unificar los `.count()` con `len()` sobre las listas ya materializadas:
- Línea 143: `ventas_procesando_count = len(ventas_procesando_qs)` (ya está en memoria)
- Línea 181: `'badge_corte': len(corte_qs)` (evitar query extra)
- Línea 183: `'badge_confeccion': len(confeccion_qs)` (evitar query extra)

Nota: estos counts serían limitados a los primeros 8 resultados. Si se necesita el count total real, usar `.count()` pero con caché separado de mayor TTL.

### Fase 2: Reemplazar Werkzeug por Waitress 🌐 (medio riesgo, alto impacto)

`run_https.py` se usa tanto en local como en producción (modo dual). Werkzeug es un servidor de desarrollo single-threaded. **Waitress** es un servidor WSGI producción-grade, multi-threaded, puro Python (sin dependencias C).

#### Comparativa: Werkzeug vs Waitress

| Característica | Werkzeug (`run_simple`) | Waitress |
|---|---|---|
| Threading | Single-threaded (o `threaded=True` con riesgos) | Multi-threaded nativo (4 threads default) |
| SSL/TLS | ✅ `ssl_context` | ✅ `ssl_context` (idéntica API) |
| Debugger | ✅ Interactivo | ❌ (no necesario, Django DEBUG pages bastan) |
| Keep-Alive | Limitado | ✅ Completo |
| Producción | ❌ No recomendado | ✅ Producción-grade |
| Dependencia | Ya instalado (transitiva de Django) | Requiere `pip install waitress` |
| Conexiones concurrentes | Encola secuencialmente | Thread pool, manejo eficiente |

#### 2.1 Agregar waitress a requirements.txt
**Archivo**: [`koux_flexible/requirements.txt`](koux_flexible/requirements.txt)

Agregar al final:
```
waitress>=3.0.0
```

#### 2.2 Migrar `run_https.py` de Werkzeug a Waitress
**Archivo**: [`run_https.py`](run_https.py)

Cambios necesarios:
- Línea 37: `from werkzeug.serving import run_simple` → `from waitress import serve`
- Líneas 152-159: Reemplazar todo el bloque `run_simple(...)` por `serve(...)`:

```python
# Antes (Werkzeug):
run_simple(
    "0.0.0.0",
    8000,
    application,
    use_reloader=False,
    use_debugger=True,
    ssl_context=ssl_context,
)

# Después (Waitress):
serve(
    application,
    host="0.0.0.0",
    port=8000,
    url_scheme="https",
    ssl_context=ssl_context,
    threads=6,               # 6 hilos para manejar las 6 conexiones del navegador
    connection_limit=50,     # Máximo 50 conexiones simultáneas
    channel_timeout=120,     # Timeout de conexión: 120s
)
```

Lo que **NO cambia**:
- `generate_ssl_cert.py` — sigue igual
- `trust_ca.py` — sigue igual
- `resolve_cert_files()` — sigue igual
- `create_ssl_context()` — sigue igual (Waitress acepta el mismo `ssl.SSLContext`)
- Modo dual local/producción — sigue igual
- `start.bat`, `start.sh`, `start-server.ps1` — siguen igual

#### 2.3 Instalación

```bash
pip install waitress
```

O si se recrea el venv:
```bash
pip install -r koux_flexible/requirements.txt
```

### Fase 3: Optimización de SQLite 🏠 (medio riesgo, solo entorno local)

> ⚠️ Estas modificaciones solo aplican al bloque `sqlite3` en [`koux_flexible/settings.py:146-151`](koux_flexible/settings.py:146). El bloque `mysql` (líneas 126-144) no se modifica — MariaDB/MySQL ya maneja concurrencia correctamente.

#### 3.1 Configurar PRAGMA para SQLite
**Archivo**: [`koux_flexible/settings.py:146-151`](koux_flexible/settings.py:146)

Agregar opciones de rendimiento:
```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {
            'timeout': 20,  # Esperar hasta 20s por lock (default: 5s)
            'init_command': (
                'PRAGMA journal_mode=WAL;'       # Write-Ahead Logging (mejor concurrencia)
                'PRAGMA synchronous=NORMAL;'      # Menos fsync, más velocidad
                'PRAGMA cache_size=-8000;'        # 8MB cache
                'PRAGMA busy_timeout=5000;'       # 5s timeout
            ),
        },
    }
}
```

WAL mode permite lecturas concurrentes mientras hay escrituras activas — ideal para el patrón de uso web.

### Fase 4: Diagnóstico Adicional 🏠 (si persiste en local)

> Solo para el entorno de pruebas local. En producción se recomienda usar herramientas como `django-silk` o el panel de slow queries de MariaDB.

#### 4.1 Agregar Django Debug Toolbar (solo local)
Para ver exactamente qué queries se ejecutan y cuánto tardan.

#### 4.2 Agregar logging de timing
En `koux_flexible/settings.py`, agregar un middleware simple que loguee el tiempo de cada request:
```python
import time
import logging
logger = logging.getLogger('koux_flexible.performance')

class RequestTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        start = time.time()
        response = self.get_response(request)
        duration = time.time() - start
        if duration > 1.0:
            logger.warning(f'SLOW REQUEST: {request.method} {request.path} ({duration:.2f}s)')
        return response
```

---

## Diagrama de Flujo

```mermaid
flowchart TD
    A[Navegador abre página] --> B[Abre 6 conexiones HTTPS]
    B --> C1[TLS Handshake 1]
    B --> C2[TLS Handshake 2]
    B --> C3[TLS Handshake 3..6]
    
    C1 --> D[Request #1 llega a Werkzeug]
    C2 --> E[Request #2 encolado]
    C3 --> F[Requests #3-6 encolados]
    
    D --> G{¿Caché válida?}
    G -->|Sí| H[Response rápida ~50ms]
    G -->|No| I[6+ queries a SQLite]
    
    I --> J{¿SQLite write lock?}
    J -->|No| K[Queries OK ~200-500ms]
    J -->|Sí| L[Espera hasta 5s por lock]
    
    K --> M[Response ~500ms]
    L --> M
    H --> M
    
    M --> N[Request #2 procesado]
    N --> O{...}
    
    E --> P{¿Timeout?}
    P -->|Sí >30s| Q[ERR_TIMEOUT]
    P -->|No| R[Response OK]
```

---

## Conclusión

**La lógica SSL NO es la causa del problema.** Los certificados se generan y validan correctamente.

La causa raíz es la **combinación de servidor single-threaded + tormentas de caché + SQLite**:
1. El navegador abre múltiples conexiones HTTPS
2. Werkzeug las procesa de a una
3. Cuando expira la caché de `nav_badges_context` (cada 30s), se disparan 6+ queries
4. Si hay un write lock de SQLite, la espera se multiplica
5. Las conexiones que esperan demasiado → `ERR_TIMEOUT`

**Soluciones priorizadas por impacto**:

| # | Solución | Archivo | Entorno | Impacto |
|---|---|---|---|---|
| 1 | Waitress multi-threaded (reemplaza Werkzeug) | [`run_https.py`](run_https.py) | 🌐 Ambos | 🔴 Crítico — elimina el cuello de botella principal |
| 2 | WAL mode + PRAGMAs en SQLite | [`koux_flexible/settings.py:146`](koux_flexible/settings.py:146) | 🏠 Local | 🔴 Crítico — permite lecturas concurrentes con SQLite |
| 3 | Cachear `branding_context` (300s TTL) | [`koux_flexible/context_processors.py:202`](koux_flexible/context_processors.py:202) | 🌐 Ambos | 🟡 Medio — ahorra 1 query por request |
| 4 | Unificar `.count()` redundantes en `nav_badges` | [`koux_flexible/context_processors.py:143`](koux_flexible/context_processors.py:143) | 🌐 Ambos | 🟡 Medio — ahorra 3 queries cada 30s |
| 5 | TTL `nav_badges` de 30s → 60s | [`koux_flexible/context_processors.py:186`](koux_flexible/context_processors.py:186) | 🌐 Ambos | 🟢 Bajo — reduce frecuencia de tormentas |

**Nueva dependencia**: `waitress>=3.0.0` (puro Python, ~200KB, sin dependencias C — funciona en Windows sin compilación).

**En producción (MariaDB/MySQL)**: soluciones #1, #3, #4, #5. Waitress es superior a Werkzeug en producción porque maneja múltiples conexiones concurrentes con keep-alive y timeouts configurables, y es un servidor WSGI producción-grade (usado por Pyramid, Flask en producción, etc.).
