# Plan: Fix Pedido Delete Modal — Centered + Number Confirmation

## Root Cause Analysis

The delete confirmation modal (line 1055 of `templates/ventas/pedido_detail.html`) uses `position: fixed` for its overlay:

```html
<div id="delete-modal" class="hidden fixed inset-0 z-50 flex items-center justify-center bg-black/40">
```

However, this modal is rendered **inside** `{% block content %}`, which is inside `<section class="px-3 py-4 ...">` at line 713-715 of `templates/base.html`. That `<section>` has CSS:

```css
#app-main > section { contain: layout style; content-visibility: auto; }
```

**The `contain: layout` property makes the `<section>` a containing block for `position: fixed` descendants** (per CSS spec). This means the modal's `fixed inset-0` is relative to the `<section>`, not the viewport. When the user scrolls down, the modal renders relative to the section's scrollable content instead of the viewport center, forcing the user to scroll to find it.

## Why moving the modal to `<body>` works

The project already has a precedent: [`moveBottomBarToBody()`](templates/ventas/pedido_detail.html:996) moves `#pdBottomBar` to `document.body` to avoid the same `contain: layout` issue. We'll follow the same pattern for the delete modal.

---

## Changes Required

### 1. [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html)

#### A. Replace the old delete modal (line 1055)

**Current** (simplified):
```html
<div id="delete-modal" class="hidden fixed inset-0 z-50 flex items-center justify-center bg-black/40">
  <div class="pd-modal-content" style="max-width:24rem;">
    ... simple confirm/cancel buttons ...
  </div>
</div>
```

**New**: Completely redesign with:
- Modal moved to `document.body` via JS on show (like `moveBottomBarToBody`)
- Full-screen backdrop overlay (`position: fixed`) appended to `<body>`
- Warning icon + title "Eliminar Pedido"
- Instruction text: "Para confirmar, ingresá el número de pedido"
- `<input>` that validates the pedido number
- "Cancelar" button (always enabled)
- "Eliminar" button (disabled until correct pedido number is typed)
- On submit: POST to `{% url 'ventas:pedido_delete' pedido.pk %}`

#### B. Update the "Eliminar" button trigger (line 840)

**Current:**
```html
<button type="button" onclick="document.getElementById('delete-modal').classList.remove('hidden')" ...>
```

**New:**
```html
<button type="button" onclick="openDeleteModal()" ...>
```

#### C. Add JavaScript functions

Add the following JS (inside the existing `<script>` block at line 920):

1. **`openDeleteModal()`** — Moves modal to `document.body`, shows it, focuses the input
2. **`closeDeleteModal()`** — Hides modal, optionally moves it back
3. **`validateDeleteInput()`** — Called on `input` event of the confirmation field; enables/disables the delete button based on whether the typed number matches `pedido.pk`
4. **`moveModalToBody()`** — Moves `#delete-modal` to `document.body` on first show (like `moveBottomBarToBody`)

#### D. CSS for the new modal

Add inside the existing `<style>` block:
- `.delete-modal-overlay` — fixed full-screen with backdrop blur
- `.delete-modal-box` — centered card with max-width
- Styling for the confirmation input
- Disabled state for the delete button
- Dark mode variants

---

### 2. No changes to [`ventas/views.py:pedido_delete`](ventas/views.py:1942)

The backend view already handles `POST` correctly:
- It soft-deletes the pedido with all its details
- Returns redirect to dashboard

No server-side changes needed since the number validation is client-side only (it prevents the form from submitting before the correct number is entered).

---

## Detailed Implementation Steps

### Step 1: Replace the modal HTML

Remove the old `<div id="delete-modal" ...>` block at line 1055.

Add new modal structure:
```html
<div id="delete-modal" class="hidden">
  <div id="delete-modal-overlay" class="delete-modal-overlay"></div>
  <div id="delete-modal-box" class="delete-modal-box" role="dialog" aria-modal="true">
    <!-- Icon -->
    <div class="delete-modal-icon-wrap"><i class="fas fa-trash"></i></div>
    <!-- Title -->
    <h3 class="delete-modal-title">Eliminar Pedido</h3>
    <!-- Instruction -->
    <p class="delete-modal-desc">
      Esta acción no se puede deshacer. Para confirmar, ingresá el número de pedido
      <strong>#{{ pedido.pk }}</strong>:
    </p>
    <!-- Input -->
    <input type="text" id="delete-confirm-input"
           class="delete-modal-input"
           placeholder="Ej: {{ pedido.pk }}"
           autocomplete="off"
           inputmode="numeric"
           pattern="[0-9]*">
    <!-- Buttons -->
    <div class="delete-modal-buttons">
      <button type="button" onclick="closeDeleteModal()" class="delete-btn-cancel">Cancelar</button>
      <form method="post" action="{% url 'ventas:pedido_delete' pedido.pk %}" id="delete-form">
        {% csrf_token %}
        <button type="submit" id="delete-confirm-btn" class="delete-btn-confirm" disabled>
          <i class="fas fa-trash"></i> Eliminar
        </button>
      </form>
    </div>
  </div>
</div>
```

### Step 2: Add CSS for the new modal

```css
/* ── Delete Modal (moved to body) ── */
#delete-modal:not(.hidden) {
  display: block;
}
.delete-modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 9998;
  background: rgba(0,0,0,0.45);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
}
.delete-modal-box {
  position: fixed;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 9999;
  background: #fff;
  border-radius: var(--r-card, 0.875rem);
  box-shadow: 0 25px 60px rgba(0,0,0,0.3);
  width: calc(100% - 2rem);
  max-width: 22rem;
  padding: 2rem 1.5rem 1.5rem;
  text-align: center;
  animation: deleteModalIn 0.2s ease-out;
}
@keyframes deleteModalIn {
  from { opacity: 0; transform: translate(-50%, -50%) scale(0.92); }
  to { opacity: 1; transform: translate(-50%, -50%) scale(1); }
}
.delete-modal-icon-wrap {
  width: 3.5rem;
  height: 3.5rem;
  border-radius: 1rem;
  background: #fef2f2;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 auto 1rem;
}
.delete-modal-icon-wrap i { font-size: 1.375rem; color: #dc2626; }
.delete-modal-title {
  font-size: 1.125rem;
  font-weight: 800;
  color: #1e293b;
  margin-bottom: 0.5rem;
}
.delete-modal-desc {
  font-size: 0.875rem;
  color: #64748b;
  line-height: 1.5;
  margin-bottom: 1.25rem;
}
.delete-modal-input {
  width: 100%;
  padding: 0.75rem 1rem;
  border: 2px solid #e2e8f0;
  border-radius: 0.75rem;
  font-size: 1.25rem;
  font-weight: 800;
  text-align: center;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
  -webkit-appearance: none;
  appearance: none;
  letter-spacing: 0.1em;
  color: #1e293b;
  background: #fff;
}
.delete-modal-input:focus {
  border-color: #ef4444;
  box-shadow: 0 0 0 3px rgba(239,68,68,0.12);
}
.delete-modal-input::placeholder {
  color: #cbd5e1;
  font-weight: 600;
}
.delete-modal-buttons {
  display: flex;
  gap: 0.75rem;
  margin-top: 1.5rem;
}
.delete-btn-cancel, .delete-btn-confirm {
  flex: 1;
  min-height: var(--touch-md, 48px);
  border-radius: 0.75rem;
  font-weight: 700;
  font-size: 0.875rem;
  cursor: pointer;
  border: 1.5px solid transparent;
  transition: all 0.15s ease;
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
}
.delete-btn-cancel {
  background: #f1f5f9;
  color: #475569;
  border-color: #e2e8f0;
}
.delete-btn-cancel:hover { background: #e2e8f0; }
.delete-btn-cancel:active { transform: scale(0.97); }
.delete-btn-confirm {
  background: #dc2626;
  color: #fff;
  border-color: #dc2626;
}
.delete-btn-confirm:hover:not(:disabled) { background: #b91c1c; }
.delete-btn-confirm:active:not(:disabled) { transform: scale(0.97); }
.delete-btn-confirm:disabled {
  opacity: 0.4;
  cursor: not-allowed;
  pointer-events: none;
}

/* Dark mode */
html.dark .delete-modal-box {
  background: #1e293b;
  box-shadow: 0 25px 60px rgba(0,0,0,0.6);
}
html.dark .delete-modal-title { color: #e2e8f0; }
html.dark .delete-modal-desc { color: #94a3b8; }
html.dark .delete-modal-icon-wrap { background: #4c0519; }
html.dark .delete-modal-icon-wrap i { color: #fca5a5; }
html.dark .delete-modal-input {
  background: #0f172a;
  border-color: #475569;
  color: #e2e8f0;
}
html.dark .delete-modal-input:focus {
  border-color: #ef4444;
  box-shadow: 0 0 0 3px rgba(239,68,68,0.2);
}
html.dark .delete-modal-input::placeholder { color: #475569; }
html.dark .delete-btn-cancel {
  background: #334155;
  color: #cbd5e1;
  border-color: #475569;
}
html.dark .delete-btn-cancel:hover { background: #475569; }
```

### Step 3: Add JavaScript functions

```javascript
/* ── Delete modal ── */
function openDeleteModal() {
  var modal = document.getElementById('delete-modal');
  if (!modal) return;
  // Move to body if not already there
  if (modal.parentNode !== document.body) {
    document.body.appendChild(modal);
    // Remove hidden class from modal container, add to children
  }
  modal.classList.remove('hidden');
  var input = document.getElementById('delete-confirm-input');
  if (input) { input.value = ''; input.focus(); }
  var btn = document.getElementById('delete-confirm-btn');
  if (btn) btn.disabled = true;
}

function closeDeleteModal() {
  var modal = document.getElementById('delete-modal');
  if (modal) modal.classList.add('hidden');
}

function validateDeleteInput() {
  var input = document.getElementById('delete-confirm-input');
  var btn = document.getElementById('delete-confirm-btn');
  if (!input || !btn) return;
  var expected = input.getAttribute('data-pedido-pk') || '';
  btn.disabled = (input.value.trim() !== expected);
}

/* Init on DOM ready or when modal is shown */
(function() {
  var input = document.getElementById('delete-confirm-input');
  if (input) {
    input.addEventListener('input', validateDeleteInput);
    input.addEventListener('keydown', function(e) {
      if (e.key === 'Enter') {
        var btn = document.getElementById('delete-confirm-btn');
        if (btn && !btn.disabled) {
          document.getElementById('delete-form').submit();
        }
      }
    });
  }
})();
```

And set the expected pedido PK in the input:
```html
<input ... data-pedido-pk="{{ pedido.pk }}" ...>
```

### Step 4: Update the delete button trigger

Line 840 change from inline onclick to:
```html
<button type="button" onclick="openDeleteModal()" class="pd-action-btn" style="background:#fef2f2;color:#991b1b;border-color:#fecaca;"><i class="fas fa-trash"></i> Eliminar</button>
```

---

## Visual Mockup

```
┌────────────────────────────┐
│         [🗑️ icon]          │
│                            │
│     Eliminar Pedido        │
│                            │
│  Esta acción no se puede   │
│  deshacer. Para confirmar, │
│  ingresá el número de      │
│  pedido #122:              │
│                            │
│       ┌──────────┐         │
│       │   122    │         │
│       └──────────┘         │
│                            │
│  ┌─────────┐ ┌──────────┐  │
│  │Cancelar │ │ Eliminar │  │
│  └─────────┘ └──────────┘  │
│                (disabled   │
│              until correct)│
└────────────────────────────┘
```

## Files Modified

| File | Change |
|------|--------|
| [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html) | Replace modal HTML at line 1055; add CSS (~60 lines); add JS functions; update button trigger at line 840 |
