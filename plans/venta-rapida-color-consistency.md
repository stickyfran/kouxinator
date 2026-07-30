# Plan: Color Consistency for Venta Rápida Interactive Elements

## Problem

The **Add buttons** and **Card headers** in [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html) have distinct type-specific colors:

| Type | Color | Add Button | Card Header |
|------|-------|------------|-------------|
| **Stock** | Indigo (`#4f46e5`) | `.vr-add-btn-stock` | `.item-row.type-stock .card-header` |
| **Libre** | Amber (`#d97706`) | `.vr-add-btn-custom` | `.item-row.type-custom .card-header` |
| **Producir** | Purple (`#9333ea`) | `.vr-add-btn-producir` | `.item-row.type-producir .card-header` |
| **Arreglo** | Rose (`#e11d48`) | `.vr-add-btn-arreglo` | `.item-row.type-arreglo .card-header` |

However, the **interactive child elements** inside the cards (color chips, talle chips, autocomplete dropdown) all use **generic Indigo** (`#4f46e5`) for their active/hover/focus states, regardless of the parent item type. This breaks color consistency, especially for **Producir** items (purple header but indigo chips).

## Affected Elements

### 1. Color Chips (`.vr-color-chip`) — lines 1405-1430

Currently always uses Indigo for hover (`#6366f1`/`#eef2ff`) and active (`#4f46e5`). **Should vary by parent `.item-row.type-*`.**

- `.item-row.type-producir` → purple (`#9333ea`/`#a855f7`)
- `.item-row.type-stock` → indigo (`#4f46e5`/`#6366f1`) — already correct

### 2. Talle Chips (`.vr-talle-chip`) — lines 1274-1313

Same issue: hover/active always uses Indigo. **Should vary by parent type.**

### 3. Autocomplete Options (`.vr-autocomplete-option`) — lines 614-628

Hover/highlighted always uses `#f0f0ff` (light indigo). **Should use type-specific tint.**

### 4. Autocomplete Input Focus (`.vr-ac-input:focus`) — lines 580-583

Focus ring always `#6366f1`. **Should use type-specific color.**

### 5. Bottom Sheet Options (`.vr-bottom-sheet-option:active`) — line 723

Active state always `#f0f0ff` (light indigo). **Should use type-specific tint.**

### 6. Dark Mode equivalents — lines 1667-1713

Same pattern in dark mode — chips and autocomplete use indigo regardless of type.

## Proposed CSS Changes

All changes go in the `<style>` block of [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html).

### Add Type-Specific CSS Variables for Chips & Autocomplete

The CSS already has `--vr-type-stock`, `--vr-type-custom`, `--vr-type-producir`, `--vr-type-arreglo` variables but they're only used for card headers. We need to extend their usage to the interactive child elements.

### Changes for Light Mode

**1. Talle chips — type-specific hover and active**

```css
/* Producir talle chips */
.item-row.type-producir .vr-talle-chip:hover {
  border-color: #a855f7;
  background: #faf5ff;
}
.item-row.type-producir .vr-talle-chip.active {
  border-color: #9333ea;
  background: #9333ea;
  color: #fff;
  box-shadow: 0 2px 8px rgba(147,51,234,0.25);
}
```

**2. Color chips — type-specific hover and active**

```css
/* Producir color chips */
.item-row.type-producir .vr-color-chip:hover {
  border-color: #a855f7;
  background: #faf5ff;
}
.item-row.type-producir .vr-color-chip.active {
  border-color: #9333ea;
  background: #9333ea;
  color: #fff;
  box-shadow: 0 2px 8px rgba(147,51,234,0.25);
}
```

**3. Autocomplete dropdown — type-specific highlight**

```css
/* Stock autocomplete */
.item-row.type-stock .vr-autocomplete-option:hover,
.item-row.type-stock .vr-autocomplete-option.highlighted {
  background: #eef2ff;
}
.item-row.type-stock .vr-ac-input:focus {
  border-color: #6366f1;
  box-shadow: 0 0 0 3px rgba(99,102,241,0.15);
}

/* Producir autocomplete */
.item-row.type-producir .vr-autocomplete-option:hover,
.item-row.type-producir .vr-autocomplete-option.highlighted {
  background: #faf5ff;
}
.item-row.type-producir .vr-ac-input:focus {
  border-color: #a855f7;
  box-shadow: 0 0 0 3px rgba(168,85,247,0.15);
}
```

**4. Bottom sheet option — type-specific active**

```css
/* Producir bottom sheet */
.item-row.type-producir .vr-bottom-sheet-option:active {
  background: #faf5ff;
}
```

### Changes for Dark Mode

**Talle/color chips in dark mode — Producir**

```css
html.dark .item-row.type-producir .vr-talle-chip:hover,
html.dark .item-row.type-producir .vr-color-chip:hover {
  border-color: #a855f7;
  background: #2e1065;
}
html.dark .item-row.type-producir .vr-talle-chip.active,
html.dark .item-row.type-producir .vr-color-chip.active {
  border-color: #a855f7;
  background: #9333ea;
}

/* Autocomplete highlight in dark mode */
html.dark .item-row.type-producir .vr-autocomplete-option:hover,
html.dark .item-row.type-producir .vr-autocomplete-option.highlighted {
  background: #2e1065;
}
```

## Files to Modify

| File | Change |
|------|--------|
| [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html) | Add type-specific CSS overrides inside the `<style>` block (after line 1430 for light mode, after line 1713 for dark mode) |

## Scope

- **Stock** items already use indigo, which matches — **no changes needed** for their default styles
- **Producir** items are the main target — their chips/dropdowns should use **purple** (`#9333ea`)
- **Libre (Custom)** and **Arreglo** don't have cascading chips or autocomplete, so no changes needed for those types
