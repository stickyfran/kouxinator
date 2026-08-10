# 🚀 ROADMAP: Prontera SPA - Expansión de Capacidades y UI/UX

Este documento detalla el plan estratégico para expandir radicalmente las capacidades de diseño, configuración y experiencia de usuario (UX) del módulo **Prontera SPA**, garantizando una retrocompatibilidad absoluta con las instalaciones actuales y sus configuraciones.

---

## 1. 🏗️ Arquitectura de Disposiciones de Header (Desktop & Mobile)

Se incorporarán múltiples motores de disposición (Layout Engines) para el header, permitiendo adaptar la SPA a diferentes identidades de marca.

### 1.1 Variantes de Disposición Estructural
- **Logo Izquierda / Menú Derecha (Actual):** Mantenido como el comportamiento predeterminado (Fallback) para no romper configuraciones existentes.
- **Logo Centro / Menú Dividido:** Logo centrado con enlaces equitativamente distribuidos a la izquierda y derecha (estilo marcas de lujo).
- **Logo Centro / Menú Abajo:** Header de doble piso donde el logo domina la parte superior y la navegación se asienta debajo en una barra horizontal dedicada.
- **Logo Derecha / Menú Izquierda:** Para lectura RTL o preferencias de diseño vanguardista.

### 1.2 Header de Doble Nivel (Double Header E-commerce)
- **Top Bar (Utility Bar):** Una franja superior delgada destinada a mensajes de promoción ("Envío gratis a partir de X"), selector de moneda/idioma, o contacto directo (WhatsApp, Teléfono).
- **Main Bar (Navigation Bar):** La barra principal con el Logo, Menú de categorías, Buscador y Carrito.
- **Transición Sticky inteligente:** Al hacer scroll, la Top Bar puede ocultarse (deslizarse hacia arriba) dejando únicamente la Main Bar fija (Sticky) para maximizar el espacio en pantalla.

---

## 2. ✨ Efectos Hover Avanzados para el Header

### 2.1 Header Hover Dinámico (Imágenes y Gradientes)
- **Soporte de Imagen en Hover:** Permitir configurar una imagen de fondo o un patrón sutil que se revele *exclusivamente* cuando el usuario pase el cursor (hover) sobre el header en estado plegado/sticky.
- **Sistema de Fallback:** Si no se define una imagen de hover, el sistema aplicará automáticamente el color de fondo definido en la configuración actual o un efecto `backdrop-filter: blur()`.
- **Transiciones Suaves:** Implementación de opacidades cruzadas (crossfade) de ~0.4s para que la revelación del fondo se sienta orgánica y fluida (Premium feel).

---

## 3. 🖱️ Interacciones y Efectos Hover en Elementos del Menú

Para elevar la experiencia táctil y visual, se agregará un selector de "Motor de Animación del Menú" con opciones de alto impacto:

### 3.1 Efecto "Gravitacional" (Estilo Dock de macOS)
- **Comportamiento:** Al pasar el cursor sobre un ítem del menú, este se amplía significativamente (ej. escala a 1.25x), mientras que los ítems adyacentes (inmediatos izquierdo y derecho) sufren un aumento proporcional menor (ej. escala a 1.12x).
- **Tecnología:** Se utilizará un cálculo dinámico de proximidad con JavaScript y CSS Transforms para calcular la distancia del cursor respecto al centro de cada ítem, logrando un desplazamiento suave e inmersivo.

### 3.2 Efecto "Magnético / Escala Simple"
- **Comportamiento:** Al hacer hover, únicamente el texto del ítem seleccionado aumenta de tamaño (escala a 1.1x) y aumenta ligeramente el `font-weight`, sin afectar a los elementos vecinos.
- **Adiciones:** Opción para acompañar el crecimiento con un destello de color (Glow) o un subrayado dinámico que se expande desde el centro.

---

## 4. 🎨 Rediseño Radical del Panel de Administración (UI/UX)

Para soportar estas nuevas y complejas opciones sin abrumar al usuario, el panel de administración en `prontera-plugin.php` recibirá una mejora sustancial.

### 4.1 Selección Visual mediante Cards (Rich Previews)
- **Eliminación de menús desplegables aburridos:** En lugar de seleccionar "Tipo de Header" en un `<select>`, se presentarán **Tarjetas Visuales (Visual Cards)** con ilustraciones SVG o GIFs pequeños demostrando exactamente cómo se comporta cada disposición.
- **Previsualizaciones en vivo (Live Demos):** Al configurar los efectos de hover (Gravitacional vs. Escala Simple), un panel de previsualización lateral simulará el efecto en tiempo real antes de guardar, utilizando CSS inyectado dinámicamente.
- **Categorización Intuitiva:** Las opciones se dividirán en sub-pestañas o acordeones limpios: *Disposición (Layout)*, *Fondos y Hover (Backgrounds)*, y *Animaciones del Menú (Micro-interactions)*.

---

## 5. 🛡️ Plan de Retrocompatibilidad y Seguridad (Zero-Break Policy)

Es fundamental que la expansión de estas capacidades no rompa ninguna configuración actual.

- **Defaults Invasivos Cero:** Todas las nuevas claves en `prontera_spa_options` tendrán un valor predeterminado que imite el comportamiento actual de la SPA. (Ej. `header_layout => 'left_logo'`, `menu_hover_effect => 'none'`, `header_hover_image => ''`).
- **Inyección Condicional de CSS/JS:** Los scripts pesados para el efecto Gravitacional solo se encolarán si el usuario explícitamente selecciona esa opción, manteniendo el rendimiento y tiempos de carga actuales de la SPA intactos para quienes no lo usen.
- **Integración con el Sistema de Backups:** Las nuevas variables heredarán el mecanismo de sanitización robusta (`sanitize_spa_options`) y se integrarán automáticamente al sistema de Backups implementado recientemente, garantizando que el diseño expandido también pueda exportarse/importarse.
