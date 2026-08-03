# Guía de Desarrollo para Opciones del Catálogo Beta (UI & Settings Guidelines)

Este documento establece la arquitectura y las reglas obligatorias para cualquier nuevo desarrollo o modificación en el módulo **Catálogo Beta** de Koux Flexible WooCommerce.

---

## 🚨 Regla de Oro: Paridad Total en Ajustes

> **Cualquier nuevo efecto visual, comportamiento de scroll, animación, disposición o tipografía que se agregue al Catálogo Beta DEBE ser configurable desde el panel de administración (`includes/class-catalogo-beta.php`).**

Nunca agregues una feature hardcodeada en `templates/catalogo-beta.php` sin su correspondiente opción en el menú de ajustes.

---

## 🛠️ Pasos Obligatorios al Agregar una Nueva Feature

### 1. Definir Valor por Defecto (`default_options`)
Asegurate de declarar la nueva variable en `Koux_Catalogo_Beta::default_options()` en `includes/class-catalogo-beta.php`.

```php
'catalogo_beta_mi_feature' => 'opcion_a',
```

### 2. Sanitizar en el Backend (`sanitize_into`)
Agregá la sanitización en `Koux_Catalogo_Beta::sanitize_into()`. Si es un selector categórico, valida contra una lista blanca (`in_array`). Si es numérico, usa `intval`/`floatval` con limites `min`/`max`.

```php
$valid = ['opcion_a', 'opcion_b'];
$clean['catalogo_beta_mi_feature'] = in_array($opts['catalogo_beta_mi_feature'] ?? '', $valid, true) ? $opts['catalogo_beta_mi_feature'] : 'opcion_a';
```

### 3. Interfaz Visual en Admin (`render_settings_tab`)
**IMPORTANTE:** Queda prohibido usar menús desplegables `<select>` abstractos siempre que sea posible ofrecer una opción visual.

* Usá **Tarjetas Visuales Clickeables** (`.cb-vcard`) con clase `.cb-vgrid`.
* Cada tarjeta debe incluir un icono, título, badge explicativo y un mini esquema en HTML/CSS (`.cb-vcard-demo`) mostrando la diferencia entre las alternativas.
* Si agregás un slider de escala o color, colocá un **Recuadro de Vista Previa Contextual** (`.cb-snippet-box`) cerca de la opción para que el administrador vea exactamente qué fragmento está modificando.

Ejemplo de tarjeta visual (`.cb-vcard`):
```html
<label class="cb-vcard <?php echo $d['catalogo_beta_mi_feature'] === 'opcion_a' ? 'active' : ''; ?>" onclick="selectVCard(this)">
    <input type="radio" name="koux_wc_sync_options[catalogo_beta_mi_feature]" value="opcion_a" <?php checked($d['catalogo_beta_mi_feature'], 'opcion_a'); ?> onchange="updateCBPreview()">
    <div class="cb-vcard-header">
        <span class="cb-vcard-icon">⚡</span>
        <span class="cb-vcard-title">Opción A</span>
    </div>
    <div class="cb-vcard-desc">Descripción clara de lo que hace.</div>
    <div class="cb-vcard-demo">Demostración mini en CSS</div>
</label>
```

### 4. Sincronización en Tiempo Real (`updateCBPreview`)
Actualizá la función JS `updateCBPreview()` en `class-catalogo-beta.php` para que:
1. Extraiga el nuevo valor mediante `getFieldVal('catalogo_beta_mi_feature')`.
2. Inyecte la variable CSS o aplique las clases necesarias en la pantalla simulada (`#cb-sim-screen`).
3. Actualice el Recuadro Contextual Aislado si aplica.

### 5. Inyección en el Template Frontend (`templates/catalogo-beta.php`)
1. Leé la opción desde `$opts = Koux_Catalogo_Beta::get_options();`.
2. Inyectá la variable CSS correspondiente en el bloque `:root` de `templates/catalogo-beta.php`.
3. O aplicá las clases/atributos de datos necesarios en la estructura DOM del catálogo.

---

## 🎨 Estándar Estético de Ajustes

* **Color principal de marca/acento:** `#c9a84c` (Dorado Koux).
* **Fondos del Admin:** `#161626` (Sección), `#0c0c18` (Tarjeta), `#0b0b14` (Inputs).
* **Feedback Inmediato:** Todo cambio debe ser instantáneo sin necesidad de guardar o recargar la página para previsualizar.
