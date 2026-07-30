# Plan: Venta Rápida — Items Container Overflow en Desktop

## Problema

En [`venta_rapida.html`](templates/ventas/venta_rapida.html), el contenedor de items (`#itemsContainer`) no tiene ninguna restricción de altura en desktop. Al agregar múltiples items (Stock, Producir, Libre, Arreglo), la lista crece verticalmente sin límite, alargando la página innecesariamente.

## Solución Propuesta

Agregar un `max-height` con `overflow-y: auto` al `#itemsContainer` **exclusivamente en desktop (≥1024px)** para que muestre al menos ~8 items antes de activar el scroll interno del contenedor.

## Cambios Requeridos

### Archivo: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html)

#### 1. Nueva regla CSS para desktop (≈ línea 1188, después del media query `@media (min-width: 1024px)` existente)

```css
/* ── Items container: scroll interno en desktop ── */
@media (min-width: 1024px) {
  #itemsContainer {
    max-height: 65vh;
    overflow-y: auto;
    overflow-x: hidden;
    padding-right: 0.25rem; /* espacio para scrollbar */
  }

  /* Scrollbar styling sutil */
  #itemsContainer::-webkit-scrollbar {
    width: 5px;
  }
  #itemsContainer::-webkit-scrollbar-track {
    background: transparent;
  }
  #itemsContainer::-webkit-scrollbar-thumb {
    background: #cbd5e1;
    border-radius: 999px;
  }
  #itemsContainer::-webkit-scrollbar-thumb:hover {
    background: #94a3b8;
  }
}
```

**Valor `max-height: 65vh`**: En un monitor 1080p (~950px viewport height), esto da ~618px para el contenedor de items. Con ~165px por item-row + gap 12px ≈ 177px por item, caben ~3-4 items visibles. En un monitor 1440p (~1300px), caben ~5-6 items. El scroll del contenedor permite ver el resto.

#### 2. Justificación del valor `65vh`

- Header del sitio: ~56px
- Canal pills card: ~56px
- Add buttons row: ~56px  
- Padding de vr-page: 6rem (96px, para el bottom bar)
- Bottom bar flotante fijo: ~64px
- Margen de seguridad: ~40px

Total overhead: ~368px. En 1080p (950px útiles): 950 - 368 = **582px** para items container → ~3 items.
En 1440p (1350px útiles): 1350 - 368 = **982px** → ~5-6 items.
En 4K (2100px útiles): 2100 - 368 = **1732px** → ~9-10 items.

`65vh` se adapta proporcionalmente a la altura real de la ventana.

#### 3. Alternativa considerada (descartada): `max-height: calc(100vh - 350px)`

Más precisa pero menos mantenible si cambia la estructura del header/sidebar.

#### 4. Consideraciones Mobile

No se aplica ningún cambio para mobile (<1024px). En mobile la página ya scrollea naturalmente y el bottom bar está fijo. No hay necesidad de scroll interno.

#### 5. Consideración sobre `#senaContainer`

El `#senaContainer` está fuera del `#itemsContainer` (ver línea ~2142), por lo que no se ve afectado. Siempre será visible debajo del contenedor de items scrolleable.

#### 6. Consideración sobre el Empty State

El `#vrEmptyState` también está fuera del `#itemsContainer` (ver línea ~2135). No se ve afectado y se oculta/muestra mediante JS según si hay items.

## Riesgos y Mitigaciones

| Riesgo | Mitigación |
|--------|------------|
| Items con autocomplete (dropdown) podrían quedar ocultos por el overflow | El autocomplete dropdown tiene `position: absolute` y `z-index: 999`, pero si el contenedor tiene `overflow: hidden` en lugar de `overflow-y: auto`, se cortaría. Usamos `overflow-y: auto` que permite que elementos posicionados absolutamente dentro del contenedor se muestren correctamente. |
| Scroll del contenedor compite con scroll de página | En desktop no hay scroll de página porque el contenido cabe en el viewport. Solo el contenedor de items scrollea internamente. |
| Dark mode | Los estilos del scrollbar se mantienen sutiles y no interfieren con el modo oscuro existente. |
