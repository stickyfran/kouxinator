# Plan: Rediseño UX de Venta Rápida (Frontend Only)

## Objetivo

Rediseñar [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html) para mejorar drásticamente la usabilidad **sin modificar un solo campo del POST ni la lógica backend**. Todos los `name` de los inputs se conservan exactamente igual. Solo cambia la presentación visual y las interacciones JS.

---

## Inventario completo de funcionalidades actuales (qué NO debe romperse)

### 1. Canales de venta (Canal Pills)
- Selector visual tipo "pills" con color y porcentaje
- Al cambiar canal: recalcula precios, filtra métodos de pago, cambia modo cliente (Uruguay/Mayorista/Otro)
- Hidden input: `name="canal"`

### 2. Cuatro tipos de items
| Tipo | Botón | Row class | POST keys | Color fondo |
|------|-------|-----------|-----------|-------------|
| Stock (Otro modelo) | `#btnAgregarItem` | `.item-row` | `items[i][modelo_pk]`, `items[i][cantidad]`, `items[i][precio]`, `items[i][metodo_pago]`, `items[i][moneda]` | slate-50 |
| Pedido libre | `#btnAgregarCustom` | `.item-row.producir-row` | `custom[i][descripcion]`, `custom[i][cantidad]`, `custom[i][precio]`, `custom[i][metodo_pago]`, `custom[i][moneda]`, `custom[i][notas]` | amber-50 |
| A producir | `#btnAgregarProducir` | `.item-row.producir-row` | `producir[i][modelo_pk]`, `producir[i][ref_modelo_pk]`, `producir[i][talle_override]`, `producir[i][cantidad]`, `producir[i][precio]`, `producir[i][metodo_pago]`, `producir[i][moneda]`, `producir[i][notas]` | purple-50 |
| Arreglo | `#btnAgregarArreglo` | `.item-row.arreglo-row` | `arreglo[i][descripcion]`, `arreglo[i][cantidad]`, `arreglo[i][precio]`, `arreglo[i][metodo_pago]`, `arreglo[i][moneda]`, `arreglo[i][taller_confeccion_id]`, `arreglo[i][notas]` | rose-50 |

### 3. Cascade selects para Stock
- `item-modelo-select`: Modelo (con stock efectivo, colores por género)
- `item-color-select`: Color (filtrado por modelo)
- `item-talle-select`: Talle (filtrado por modelo+color, ordenado por talles estándar)
- `item-modelo-pk-input`: Hidden, se completa al elegir talle
- Precio se auto-completa con `getPrecio(precioLista, metodoId)`
- Búsqueda parcial por teclas en selects de modelo

### 4. Cascade selects para A Producir
- `producir-modelo-select`: Modelo (todos, sin filtrar por stock)
- `producir-color-select`: Color
- `producir-talle-select`: Talle (siempre los 8 talles completos)
- `producir-modelo-pk-input`: Hidden para coincidencia exacta
- `producir-ref-modelo-pk-input`: Hidden para referencia (talle no existe)
- `producir-talle-override-input`: Hidden para talle override
- Lógica: si talle existe → pk directo; si no → ref + talle_override

### 5. Stock tracking en tiempo real
- `getCommittedQtyByModeloPk()`: suma cantidades ya comprometidas en otras rows
- `effectiveStockForModelo(pk)`: stock global − committed
- `refreshAllStockDropdowns()`: reconstruye todos los dropdowns reflejando committed stock
- Los selects muestran `(N)` unidades disponibles en tiempo real

### 6. Cliente
- Hidden `name="canal"` determina modo
- Uruguay: label fijo, cliente FK automático
- Mayorista: `<select id="id_cliente">` con autofill de teléfono y dirección
- Otro: campos libres (nombre, teléfono, dirección, localidad)
- `name="nombre_comprador"`, `name="telefono_cliente"`, `name="direccion_cliente"`, `name="localidad_cliente"`

### 7. Envío
- Checkbox `name="requiere_envio"` + input `name="costo_envio"`
- Afecta el total estimado (suma costo_envio si el checkbox está checked)

### 8. Seña
- Visible solo si hay items `.producir-row` o `.arreglo-row`
- Input `name="monto_sena"`

### 9. Imágenes
- File input múltiple `name="imagenes"` con preview grid
- Muestra thumbnails antes de subir

### 10. Notas
- Textarea `name="notas"`

### 11. Total estimado
- `recalcTotal()`: suma precio × cantidad de todos los items + costo envío (si aplica)

### 12. Validación JS al submit
- Anti-doble-click (`dataset.submitting`)
- Validación de cascade completo (modelo, talle, color)
- Validación de stock agregado: `validateAggregatedStock()` verifica que filas con mismo modelo_pk no excedan stock
- Banner de errores con scroll-to
- Limpieza de errores al editar

### 13. Prefill (importación MercadoLibre/WooCommerce)
- Banner info con tabla de items importados
- `prefillReferenceItems` para pre-selección en cascada
- `autoAddPrefillItems()`: crea rows automáticas si no hay items manuales
- `tryPrefillPreselect(idx)`: al agregar manual, pre-selecciona modelo/color/talle

### 14. PrecioFormatter
- API: `parse()`, `set()`, `attach()`, `validate()`, `init()`
- Todos los inputs con `data-pf` se formatean automáticamente

### 15. Métodos de pago
- `filterMetodosByCanal()`: filtra opciones según los esquemas del canal actual
- Default por canal: `defaultsMap[canalId]`
- `updatePricesByCanal()`: recalcula precios al cambiar canal

---

## Problemas identificados (dolor UX)

1. **Layout monolítico y denso**: 1740 líneas, CSS/HTML/JS todo mezclado en un solo archivo
2. **Items rows demasiado compactos**: Todos los controles en una sola fila horizontal que se desborda en pantallas chicas
3. **Cascade de 3 clicks**: Modelo → Color → Talle requiere 3 selecciones secuenciales; no hay búsqueda rápida
4. **Los botones "Agregar" son texto pequeño**: Poco visibles, compiten visualmente con las pills
5. **Sección cliente confusa**: Mezcla canal-pills con selects condicionales en una misma fila apretada
6. **Sin atajos de teclado**: Para usuarios frecuentes no hay forma de acelerar
7. **Imágenes y notas en 2 columnas**: En mobile se apilan verticalmente pero pierden relación visual
8. **Botón flotante tapa contenido**: El padding-bottom es un workaround
9. **Sin feedback visual de progreso**: No se ve de un vistazo cuántos items hay ni su estado
10. **Código JS sin estructura modular**: Funciones globales, mezcla de lógica

---

## Estrategia de rediseño

### Principios
1. **Cero cambios en el backend** – todos los `name` de inputs se conservan
2. **Misma semántica de POST** – el servidor recibe exactamente los mismos datos
3. **Mejora incremental** – cada mejora es independiente
4. **Mobile-first responsive** – priorizar usabilidad en tablets y celulares
5. **Progresivo enhancement** – funcionalidad base sin JS debe seguir funcionando

### Cambios propuestos

#### A. Layout general: De "scroll infinito" a "dashboard"
```
┌─────────────────────────────────────────────────────┐
│  [Canal Pills: Local | Web | ML | ...]              │
├──────────────────────┬──────────────────────────────┤
│  ITEMS               │  RESUMEN / CLIENTE           │
│  ┌─────────────────┐ │  ┌────────────────────────┐  │
│  │ + Stock  + Libre │  │  Total: $12,500          │  │
│  │ + Prod   + Arreg │  │  Items: 3  │  Seña: $0   │  │
│  └─────────────────┘ │  └────────────────────────┘  │
│  ┌─────────────────┐ │  ┌────────────────────────┐  │
│  │ Item 1: Nike M  │  │  Cliente                  │  │
│  │ Negro · L · x2  │  │  [Nombre] [Tel] [Dir]    │  │
│  │ $8,000 · EFECT  │  │  [Localidad]              │  │
│  │ [× quitar]      │  │  ☐ Requiere envío  $500  │  │
│  └─────────────────┘ │  └────────────────────────┘  │
│  ┌─────────────────┐ │  ┌────────────────────────┐  │
│  │ Item 2: A prod. │  │  Imágenes                 │  │
│  │ Adidas F · Rojo │  │  [Dropzone / previews]    │  │
│  │ x1 · $4,500     │  └────────────────────────┘  │
│  └─────────────────┘ │  ┌────────────────────────┐  │
│                      │  │ Notas                   │  │
│                      │  │ [textarea]              │  │
│                      │  └────────────────────────┘  │
├──────────────────────┴──────────────────────────────┤
│              [✓ Confirmar Venta]                     │
└─────────────────────────────────────────────────────┘
```

#### B. Items: De fila horizontal a cards compactas
Cada item se renderiza como una **card** con:
- **Header**: Badge de tipo (Stock/Prod/Libre/Arreglo) + botón quitar
- **Body**: Modelo en selector grande con búsqueda inline, color/talle como chips debajo
- **Footer**: Cantidad, Precio, Método de pago, Moneda en línea horizontal
- **Para Stock**: Un solo selector con búsqueda tipo autocomplete (Modelo · Color · Talle) que reemplaza los 3 selects

#### C. Selector de modelo: De 3 selects a 1 autocomplete
Para **Stock items**, reemplazar los 3 selects cascada por un solo campo de búsqueda que:
- Muestra sugerencias en tiempo real mientras se escribe
- Formato: `"Nike Air" — Negro · L (3 en stock)`
- Al seleccionar, completa automáticamente pk, precio, y muestra color+talle como chips
- Sigue respetando `getCommittedQtyByModeloPk()` y `effectiveStockForModelo()`

Para **A Producir**, igual pero sin filtrar por stock (usa `todosModelos`).

#### D. Cliente: Sección independiente y clara
- Los campos de cliente ahora son un panel propio en la columna derecha
- El modo (Uruguay/Mayorista/Otro) se determina automáticamente por la pill seleccionada
- Mayorista: dropdown con búsqueda + autofill visible
- Sin modo mayorista: campos de texto normales

#### E. Botón de confirmación: Fijo abajo con contador
- Muestra cantidad de items y total en el botón: `✓ Confirmar Venta · 3 items · $12,500`
- Se actualiza en tiempo real con `recalcTotal()`
- Transición suave al hacer hover, spinner al enviar

#### F. Imágenes: Dropzone con drag & drop
- Área de drop con mensaje "Arrastrá imágenes aquí o click para seleccionar"
- Previews en miniatura con botón de quitar individual
- Contador visible

#### G. Toasts / Feedback
- Al agregar/quitar items, mini-animaciones
- Errores de validación más visuales (shake + highlight)
- Banner de error con scroll automático

---

## Plan de implementación (pasos)

### Paso 1: Extraer CSS a un bloque organizado
- Mover estilos a `<style>` bien organizado con secciones comentadas
- Agregar variables CSS para colores de canales y tipos de items
- Preparar clases utilitarias reutilizables

### Paso 2: Refactorizar layout principal (2 columnas)
- Columna izquierda (60%): Canal pills + Items container + botones Agregar
- Columna derecha (40%): Cliente + Envío + Imágenes + Notas + Total
- Responsive: en mobile (< 1024px), columna derecha colapsa debajo
- El botón Confirmar queda como barra fija inferior (sticky footer)

### Paso 3: Rediseñar items como cards
- Cada item-row se convierte en una card con border-left de color según tipo
- Header con tipo (ícono + texto) y botón × para quitar
- Los selects cascade de stock se consolidan en un solo input de búsqueda con dropdown
- Los controles de cantidad/precio/pago/moneda quedan en una toolbar inferior

### Paso 4: Implementar autocomplete para Stock
- Input de texto con búsqueda en `modelosStock`
- Dropdown con resultados filtrados mostrando: nombre · color · talle (stock disponible)
- Al seleccionar, se completa el hidden `items[i][modelo_pk]` y el precio
- El dropdown respeta `effectiveStockForModelo()` en tiempo real
- Las opciones se colorean por género

### Paso 5: Simplificar "A Producir"
- Mismo autocomplete que Stock pero usando `todosModelos`
- Si el talle no existe, se marca visualmente "(nuevo talle)" y se usan ref_modelo_pk + talle_override

### Paso 6: Rediseñar sección Cliente
- Panel propio con título "Cliente"
- Modo Uruguay: badge + campos readonly
- Modo Mayorista: dropdown con búsqueda + campos autocompletados
- Modo Otro: campos editables
- Envío integrado como toggle con input de costo que aparece/desaparece

### Paso 7: Mejorar imágenes y notas
- Dropzone con drag & drop + click
- Preview grid con miniaturas y botón × individual
- Notas en panel independiente

### Paso 8: Refactorizar JavaScript
- Mantener todas las funciones actuales pero organizarlas en namespaces
- `VR.Stock.*`, `VR.Producir.*`, `VR.Cliente.*`, `VR.Utils.*`
- El autocomplete es un componente nuevo pero internamente llama a las mismas funciones
- `PrecioFormatter` se sigue usando igual
- Todos los event listeners y la lógica de POST se conservan intactos

### Paso 9: Agregar animaciones y micro-interacciones
- Transiciones al agregar/quitar items
- Shake en items con error de validación
- Pulso suave en el total cuando cambia
- Fade in/out de secciones condicionales (seña, envío)

### Paso 10: Probar todos los flujos
- [ ] Venta desde modelo directo (`/venta-rapida/123/`)
- [ ] Venta con items de stock (cascade normal)
- [ ] Venta con items de stock (múltiples items mismo modelo)
- [ ] Venta con "Pedido libre"
- [ ] Venta con "A producir" (talle existente)
- [ ] Venta con "A producir" (talle nuevo)
- [ ] Venta con "Arreglo"
- [ ] Combinación de todos los tipos
- [ ] Cambio de canal y recálculo de precios
- [ ] Cambio de método de pago y recálculo
- [ ] Validación de stock (exceso de cantidad)
- [ ] Validación de cascade incompleto
- [ ] Prefill MercadoLibre
- [ ] Prefill WooCommerce
- [ ] Imágenes (upload + preview)
- [ ] Envío (toggle + costo)
- [ ] Seña (visibilidad condicional)
- [ ] Submit anti-doble-click
- [ ] Mobile responsive (< 768px)
- [ ] Tablet responsive (768-1024px)
