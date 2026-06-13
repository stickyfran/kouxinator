<?php
/**
 * Template: KouXinator Order Tracking (público)
 *
 * Muestra al cliente el estado completo de su pedido:
 * estado logístico, items con estado de producción, tracking de envío, garantía.
 *
 * Se carga cuando WordPress matchea /pedidos/AA{nro}/
 *
 * Variables disponibles (globales):
 *   $koux_tracking_order_id  → int, ID de la orden en WooCommerce
 *   $koux_tracking_year      → int, año de 2 dígitos (ej: 26)
 */

// Evitar acceso directo
if (!defined('ABSPATH')) { exit; }

$pedido_id = (int) ($GLOBALS['koux_tracking_order_id'] ?? 0);

if ($pedido_id <= 0) {
    status_header(404);
    echo '<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8"><title>Pedido no encontrado</title></head><body>';
    echo '<div style="max-width:720px;margin:60px auto;padding:20px;text-align:center;font-family:sans-serif;">';
    echo '<h2>🔍 Pedido no encontrado</h2>';
    echo '<p>No se pudo identificar el número de pedido. Verificá el enlace o contactanos.</p>';
    echo '</div></body></html>';
    return;
}

// ── 1. Intentar resolver vía WooCommerce (pedidos importados) ──
$woo_order_id = 0;
$wc_found = false;
$wc_order = null;

if (class_exists('Kouxinator_WC_Integration')) {
    $woo_order_id = Kouxinator_WC_Integration::resolve_woo_id_from_pedido($pedido_id);
}

if ($woo_order_id > 0 && function_exists('wc_get_order')) {
    $wc_order = wc_get_order($woo_order_id);
    $wc_found = ($wc_order && $wc_order->get_id() > 0);
}

// ── 2. Obtener datos enriquecidos de Django ──
$django = ['found' => false, 'data' => null, 'error' => ''];
if (class_exists('Kouxinator_WC_Integration')) {
    if ($woo_order_id > 0) {
        // Pedido importado: resolver por WooCommerce ID
        $django = Kouxinator_WC_Integration::resolve_order($woo_order_id);
    } else {
        // Pedido local sin vínculo WooCommerce: resolver directamente
        $django = Kouxinator_WC_Integration::resolve_order_by_pedido_direct($pedido_id);
    }
}

// ── 3. Garantía ──
$garantia = null;
if ($wc_found) {
    $fecha_creacion = $django['found'] ? ($django['data']['fecha_creacion'] ?? '') : $wc_order->get_date_created()->date('Y-m-d H:i:s');
} else {
    $fecha_creacion = '';
}
if ($fecha_creacion && class_exists('Kouxinator_WC_Integration')) {
    $garantia = Kouxinator_WC_Integration::calcular_garantia($fecha_creacion);
}

$terminos_garantia = '';
if (class_exists('Kouxinator_WC_Integration')) {
    $opts = get_option('koux_wc_sync_options', []);
    $terminos_garantia = $opts['garantia_terminos'] ?? '';
}

// ── 4. Helper functions ──
function koux_fmt_price($val) {
    return '$' . number_format((float) $val, 2, ',', '.');
}

function koux_fmt_date_ar($date_str) {
    if (!$date_str) return '—';
    try {
        $dt = new DateTime($date_str);
        return $dt->format('d/m/Y');
    } catch (\Exception $e) {
        return $date_str;
    }
}

function koux_fmt_datetime_ar($date_str) {
    if (!$date_str) return '—';
    try {
        $dt = new DateTime($date_str);
        return $dt->format('d/m/Y H:i');
    } catch (\Exception $e) {
        return $date_str;
    }
}

?>

<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex,nofollow">
<title><?php echo esc_html('KouX — Pedido #' . $woo_order_id); ?></title>
<style>
/* ── KouX Order Tracking CSS ── */
:root {
    --koux-bg: #f8fafc;
    --koux-card: #ffffff;
    --koux-border: #e2e8f0;
    --koux-text: #1e293b;
    --koux-muted: #64748b;
    --koux-primary: #4f46e5;
    --koux-accent: #f59e0b;
    --koux-success: #16a34a;
    --koux-danger: #dc2626;
    --koux-radius: 12px;
    --koux-shadow: 0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.04);
}
.koux-track-wrap {
    max-width: 800px;
    margin: 0 auto;
    padding: 20px 16px 40px;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: var(--koux-text);
    line-height: 1.6;
}
.koux-track-wrap * { box-sizing: border-box; }

.koux-track-header {
    text-align: center;
    margin-bottom: 28px;
}
.koux-track-header h1 {
    font-size: clamp(1.3rem, 4vw, 1.8rem);
    font-weight: 800;
    margin: 0 0 4px;
    color: var(--koux-text);
    letter-spacing: -0.02em;
}
.koux-track-header .subtitle {
    color: var(--koux-muted);
    font-size: 0.95rem;
}

.koux-card {
    background: var(--koux-card);
    border: 1px solid var(--koux-border);
    border-radius: var(--koux-radius);
    box-shadow: var(--koux-shadow);
    padding: 20px;
    margin-bottom: 16px;
}
.koux-card-title {
    font-size: 1rem;
    font-weight: 700;
    margin: 0 0 12px;
    display: flex;
    align-items: center;
    gap: 8px;
    letter-spacing: -0.01em;
}
.koux-card-title .icon { font-size: 1.2rem; }

/* ── Badges ── */
.koux-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 10px;
    border-radius: 20px;
    font-size: 0.8rem;
    font-weight: 600;
    white-space: nowrap;
}
.koux-badge-vigente { background: #dcfce7; color: #16a34a; }
.koux-badge-vencida { background: #fee2e2; color: #dc2626; }

/* ── Summary Grid ── */
.koux-summary {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 12px;
}
.koux-summary-item {
    text-align: center;
    padding: 12px 8px;
    background: var(--koux-bg);
    border-radius: 8px;
}
.koux-summary-item .label {
    font-size: 0.75rem;
    color: var(--koux-muted);
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-bottom: 4px;
}
.koux-summary-item .value {
    font-size: 1.1rem;
    font-weight: 700;
}

/* ── Product Table ── */
.koux-prod-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
}
.koux-prod-table th {
    text-align: left;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--koux-muted);
    padding: 8px 10px;
    border-bottom: 2px solid var(--koux-border);
}
.koux-prod-table td {
    padding: 10px;
    border-bottom: 1px solid var(--koux-border);
    vertical-align: middle;
}
.koux-prod-table tr:last-child td { border-bottom: none; }
.koux-prod-dot {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-right: 6px;
}

/* ── Timeline ── */
.koux-timeline {
    position: relative;
    padding-left: 28px;
}
.koux-timeline::before {
    content: '';
    position: absolute;
    left: 11px;
    top: 4px;
    bottom: 4px;
    width: 2px;
    background: var(--koux-border);
}
.koux-tl-item {
    position: relative;
    margin-bottom: 16px;
    padding-left: 8px;
}
.koux-tl-item:last-child { margin-bottom: 0; }
.koux-tl-dot {
    position: absolute;
    left: -21px;
    top: 4px;
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--koux-primary);
    border: 2px solid #fff;
    box-shadow: 0 0 0 2px var(--koux-primary);
}
.koux-tl-dot.pending {
    background: #fff;
    box-shadow: 0 0 0 2px var(--koux-border);
}
.koux-tl-state {
    font-weight: 700;
    font-size: 0.95rem;
}
.koux-tl-date {
    font-size: 0.8rem;
    color: var(--koux-muted);
    margin-top: 2px;
}
.koux-tl-extra {
    font-size: 0.82rem;
    color: var(--koux-muted);
    margin-top: 4px;
    padding: 6px 10px;
    background: var(--koux-bg);
    border-radius: 6px;
}

/* ── Garantía ── */
.koux-garantia-expand {
    display: none;
    margin-top: 12px;
    padding: 14px;
    background: var(--koux-bg);
    border-radius: 8px;
    font-size: 0.88rem;
    line-height: 1.7;
    border-left: 3px solid var(--koux-primary);
}
.koux-garantia-expand h4,
.koux-garantia-expand h5 { margin: 0 0 8px; }
.koux-garantia-expand p { margin: 0 0 8px; }
.koux-garantia-expand *:last-child { margin-bottom: 0; }
.koux-garantia-toggle {
    background: none;
    border: none;
    color: var(--koux-primary);
    cursor: pointer;
    font-size: 0.88rem;
    font-weight: 600;
    padding: 0;
    text-decoration: underline;
    text-underline-offset: 3px;
}

/* ── Data row ── */
.koux-data-row {
    display: flex;
    gap: 8px;
    margin-bottom: 6px;
    font-size: 0.92rem;
}
.koux-data-row .key {
    color: var(--koux-muted);
    min-width: 90px;
}

/* ── Alerts ── */
.koux-alert {
    padding: 12px 16px;
    border-radius: 8px;
    font-size: 0.9rem;
    margin-bottom: 16px;
    display: flex;
    align-items: flex-start;
    gap: 8px;
}
.koux-alert-info    { background: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; }
.koux-alert-warning { background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }
.koux-alert-error   { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }

/* ── Responsive ── */
@media (max-width: 600px) {
    .koux-track-wrap { padding: 12px 10px 30px; }
    .koux-card { padding: 14px; }
    .koux-summary { grid-template-columns: repeat(2, 1fr); gap: 8px; }
    .koux-prod-table { font-size: 0.8rem; }
    .koux-prod-table th, .koux-prod-table td { padding: 6px 6px; }
}
</style>

<div class="koux-track-wrap">

    <div class="koux-track-header">
        <h1>🧵 KouX — Seguimiento de tu Pedido</h1>
        <p class="subtitle">Pedido <strong>#<?php echo (int) $pedido_id; ?></strong></p>
    </div>

    <?php if (!$wc_found && !$django['found']): ?>
        <?php /* ── Caso: Pedido no existe en Django/WooCommerce ── */ ?>
        <div class="koux-alert koux-alert-error">
            <span>🔍</span>
            <span><strong>Pedido #<?php echo (int) $pedido_id; ?> no encontrado.</strong><br>
            Verificá que el número de orden sea correcto. Si creés que es un error, contactanos.</span>
        </div>
        <p style="text-align:center;">
            <a href="<?php echo esc_url(home_url('/')); ?>" style="color:var(--koux-primary);text-decoration:none;font-weight:600;">← Volver a la tienda</a>
        </p>

    <?php else: ?>
        <?php /* ── Pedido encontrado en WooCommerce ── */ ?>

        <?php if (!$django['found']): ?>
            <?php /* ── Aviso: sin datos de Django ── */ ?>
            <div class="koux-alert koux-alert-info">
                <span>ℹ️</span>
                <span><strong>Estamos preparando tu pedido.</strong><br>
                La información detallada de producción y seguimiento estará disponible pronto. ¡Gracias por tu paciencia!</span>
            </div>
        <?php endif; ?>

        <?php if ($django['found'] && !empty($django['error'])): ?>
            <div class="koux-alert koux-alert-warning">
                <span>⚠️</span>
                <span>La información de producción no está disponible en este momento. Se muestran los datos básicos de tu compra.</span>
            </div>
        <?php endif; ?>

        <?php
        $d = $django['data'] ?? [];
        $cliente_nombre = $d['nombre_comprador'] ?? '';
        if (empty($cliente_nombre)) {
            $cliente_nombre = $wc_order->get_billing_first_name() . ' ' . $wc_order->get_billing_last_name();
        }
        $cliente_email = $wc_order->get_billing_email();
        $cliente_phone = $d['telefono_envio'] ?? $wc_order->get_billing_phone();
        $direccion    = $d['direccion_envio'] ?? ($wc_order->get_shipping_address_1() . ', ' . $wc_order->get_shipping_city());
        $localidad    = $d['localidad_envio'] ?? $wc_order->get_shipping_state();
        ?>

        <?php /* ── 1. RESUMEN ── */ ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">📦</span> Resumen del Pedido</div>
            <div class="koux-summary">
                <div class="koux-summary-item">
                    <div class="label">Fecha</div>
                    <div class="value"><?php echo esc_html(koux_fmt_date_ar($d['fecha_creacion'] ?? $wc_order->get_date_created()->date('Y-m-d H:i:s'))); ?></div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Estado</div>
                    <div class="value" style="color:<?php echo esc_attr($d['estado_logistico_color'] ?? '#6366f1'); ?>">
                        <?php echo esc_html($d['estado_logistico_nombre'] ?? $wc_order->get_status()); ?>
                    </div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Total</div>
                    <div class="value"><?php echo esc_html(koux_fmt_price($d['monto_total'] ?? $wc_order->get_total())); ?></div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Método de Pago</div>
                    <div class="value" style="font-size:0.95rem;">
                        <?php echo esc_html($d['moneda_pago'] ?? $wc_order->get_currency()); ?>
                        <?php echo esc_html($wc_order->get_payment_method_title()); ?>
                    </div>
                </div>
                <?php if ($d['requiere_envio']): ?>
                <div class="koux-summary-item">
                    <div class="label">Envío</div>
                    <div class="value" style="font-size:0.85rem;"><?php echo esc_html($d['estado_envio_label']); ?></div>
                </div>
                <?php endif; ?>
            </div>
        </div>

        <?php /* ── 2. DATOS DEL CLIENTE ── */ ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">👤</span> Datos del Cliente</div>
            <div class="koux-data-row"><span class="key">Nombre</span> <strong><?php echo esc_html($cliente_nombre); ?></strong></div>
            <?php if ($cliente_email): ?>
            <div class="koux-data-row"><span class="key">Email</span> <?php echo esc_html($cliente_email); ?></div>
            <?php endif; ?>
            <?php if ($cliente_phone): ?>
            <div class="koux-data-row"><span class="key">Teléfono</span> <?php echo esc_html($cliente_phone); ?></div>
            <?php endif; ?>
        </div>

        <?php /* ── 3. PRODUCTOS ── */ ?>
        <?php
        $items = $d['items'] ?? [];
        if (empty($items)) {
            // Fallback: usar line items de WooCommerce
            $wc_items = $wc_order->get_items();
        }
        ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">🛒</span> Productos</div>
            <?php if (!empty($items)): ?>
            <table class="koux-prod-table">
                <thead>
                    <tr>
                        <th>Producto</th>
                        <th>Detalle</th>
                        <th style="text-align:right;">Precio</th>
                        <th>Estado</th>
                    </tr>
                </thead>
                <tbody>
                    <?php foreach ($items as $item):
                        $desc = $item['descripcion'] ?? '';
                        $modelo = $item['modelo_nombre'] ?? '';
                        $talle  = $item['modelo_talle'] ?? '';
                        $color  = $item['modelo_color'] ?? '';
                        $nombre = $modelo ?: $desc ?: 'Producto';
                        $detalle = trim(($talle ? 'Talle ' . esc_html($talle) : '') . ($color ? ' · ' . esc_html($color) : ''));
                        if (empty($detalle)) $detalle = $item['modelo_genero'] ?? '';
                    ?>
                    <tr>
                        <td><strong><?php echo esc_html($nombre); ?></strong></td>
                        <td style="color:var(--koux-muted);font-size:0.85rem;"><?php echo esc_html($detalle); ?></td>
                        <td style="text-align:right;font-weight:600;"><?php echo esc_html(koux_fmt_price($item['precio_final_cobrado'])); ?></td>
                        <td>
                            <span class="koux-prod-dot" style="background:<?php echo esc_attr($item['estado_produccion_color']); ?>;"></span>
                            <span style="font-size:0.82rem;"><?php echo esc_html($item['estado_produccion_icon'] . ' ' . $item['estado_produccion_label']); ?></span>
                        </td>
                    </tr>
                    <?php endforeach; ?>
                </tbody>
            </table>
            <?php elseif (!empty($wc_items)): ?>
            <table class="koux-prod-table">
                <thead><tr><th>Producto</th><th style="text-align:right;">Precio</th></tr></thead>
                <tbody>
                    <?php foreach ($wc_items as $wci):
                        $prod = $wci->get_product();
                        $nombre = $wci->get_name();
                        $attrs = $prod ? $prod->get_attribute('pa_talle') : '';
                    ?>
                    <tr>
                        <td><strong><?php echo esc_html($nombre); ?></strong></td>
                        <td style="text-align:right;font-weight:600;"><?php echo esc_html(koux_fmt_price($wci->get_total())); ?></td>
                    </tr>
                    <?php endforeach; ?>
                </tbody>
            </table>
            <?php else: ?>
            <p style="color:var(--koux-muted);text-align:center;">No hay detalles de productos disponibles.</p>
            <?php endif; ?>
        </div>

        <?php /* ── 4. TRACKING DE ENVÍO ── */ ?>
        <?php if ($d['requiere_envio'] && !empty($d['tracking'])): ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">🚚</span> Seguimiento de Envío</div>
            <div class="koux-timeline">
                <?php
                $estados_posibles = ['ENVIAR', 'EN_CAMINO', 'ENTREGADO'];
                $alcanzados = array_column($d['tracking'], 'estado');
                $mostrados = [];
                foreach ($d['tracking'] as $t):
                    $mostrados[] = $t['estado'];
                ?>
                <div class="koux-tl-item">
                    <div class="koux-tl-dot"></div>
                    <div class="koux-tl-state"><?php echo esc_html(Kouxinator_WC_Integration::estado_envio_label($t['estado'])); ?></div>
                    <div class="koux-tl-date"><?php echo esc_html(koux_fmt_datetime_ar($t['fecha'])); ?></div>
                    <?php if (!empty($t['numero_seguimiento'])): ?>
                    <div class="koux-tl-extra">
                        📮 Tracking: <strong><?php echo esc_html($t['numero_seguimiento']); ?></strong>
                        <?php if (!empty($t['correo_estado'])): ?>
                            · <?php echo esc_html($t['correo_estado']); ?>
                        <?php endif; ?>
                    </div>
                    <?php endif; ?>
                </div>
                <?php endforeach; ?>
                <?php /* Mostrar estados pendientes */ ?>
                <?php foreach ($estados_posibles as $ep):
                    if (in_array($ep, $mostrados)) continue;
                ?>
                <div class="koux-tl-item" style="opacity:0.5;">
                    <div class="koux-tl-dot pending"></div>
                    <div class="koux-tl-state"><?php echo esc_html(Kouxinator_WC_Integration::estado_envio_label($ep)); ?></div>
                    <div class="koux-tl-date">Pendiente</div>
                </div>
                <?php endforeach; ?>
            </div>
        </div>
        <?php elseif ($d['requiere_envio']): ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">🚚</span> Seguimiento de Envío</div>
            <p style="color:var(--koux-muted);text-align:center;">El seguimiento aún no tiene movimientos registrados.</p>
        </div>
        <?php endif; ?>

        <?php /* ── 5. PAGOS ── */ ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">💳</span> Pagos</div>
            <?php
            $total = (float) ($d['monto_total'] ?? $wc_order->get_total());
            $sena = (float) ($d['monto_sena'] ?? 0);
            $pagos_list = $d['pagos'] ?? [];
            $pagado = $sena;
            foreach ($pagos_list as $pp) { $pagado += (float) ($pp['monto'] ?? 0); }
            $pendiente = max(0, $total - $pagado);
            ?>
            <div class="koux-summary" style="margin-bottom:12px;">
                <div class="koux-summary-item">
                    <div class="label">Total</div>
                    <div class="value"><?php echo esc_html(koux_fmt_price($total)); ?></div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Pagado</div>
                    <div class="value" style="color:var(--koux-success);"><?php echo esc_html(koux_fmt_price($pagado)); ?></div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Pendiente</div>
                    <div class="value" style="color:<?php echo $pendiente > 0 ? 'var(--koux-danger)' : 'var(--koux-success)'; ?>;">
                        <?php echo esc_html(koux_fmt_price($pendiente)); ?>
                    </div>
                </div>
            </div>
            <?php if (!empty($pagos_list)): ?>
            <table class="koux-prod-table" style="font-size:0.82rem;">
                <thead><tr><th>Fecha</th><th>Método</th><th style="text-align:right;">Monto</th></tr></thead>
                <tbody>
                    <?php foreach ($pagos_list as $pp): ?>
                    <tr>
                        <td><?php echo esc_html(koux_fmt_datetime_ar($pp['fecha'])); ?></td>
                        <td><?php echo esc_html($pp['metodo_pago'] ?? '—'); ?></td>
                        <td style="text-align:right;font-weight:600;"><?php echo esc_html(koux_fmt_price($pp['monto'])); ?></td>
                    </tr>
                    <?php endforeach; ?>
                    <?php if ($sena > 0): ?>
                    <tr>
                        <td><?php echo esc_html(koux_fmt_date_ar($d['fecha_creacion'])); ?></td>
                        <td>Seña inicial</td>
                        <td style="text-align:right;font-weight:600;"><?php echo esc_html(koux_fmt_price($sena)); ?></td>
                    </tr>
                    <?php endif; ?>
                </tbody>
            </table>
            <?php endif; ?>
        </div>

        <?php /* ── 6. GARANTÍA ── */ ?>
        <?php if ($garantia): ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">🛡️</span> Garantía (<?php echo (int) $garantia['duracion_anios']; ?> año<?php echo $garantia['duracion_anios'] != 1 ? 's' : ''; ?>)</div>
            <div class="koux-summary" style="margin-bottom:8px;">
                <div class="koux-summary-item">
                    <div class="label">Estado</div>
                    <div class="value">
                        <span class="koux-badge <?php echo $garantia['vigente'] ? 'koux-badge-vigente' : 'koux-badge-vencida'; ?>">
                            <?php echo $garantia['vigente'] ? '✅ Vigente' : '❌ Vencida'; ?>
                        </span>
                    </div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Fecha de Compra</div>
                    <div class="value" style="font-size:0.95rem;"><?php echo esc_html($garantia['fecha_compra']); ?></div>
                </div>
                <div class="koux-summary-item">
                    <div class="label">Vencimiento</div>
                    <div class="value" style="font-size:0.95rem;"><?php echo esc_html($garantia['fecha_vencimiento']); ?></div>
                </div>
                <?php if ($garantia['vigente']): ?>
                <div class="koux-summary-item">
                    <div class="label">Días Restantes</div>
                    <div class="value" style="font-size:0.95rem;"><?php echo (int) $garantia['dias_restantes']; ?> días</div>
                </div>
                <?php endif; ?>
            </div>
            <?php if (!empty($terminos_garantia)): ?>
            <div style="margin-top:8px;">
                <button class="koux-garantia-toggle" onclick="var el=document.getElementById('koux-garantia-content');el.style.display=el.style.display==='block'?'none':'block';this.textContent=el.style.display==='block'?'📋 Ocultar bases y condiciones ▲':'📋 Ver bases y condiciones ▼';">
                    📋 Ver bases y condiciones ▼
                </button>
                <div id="koux-garantia-content" class="koux-garantia-expand">
                    <?php echo wp_kses_post($terminos_garantia); ?>
                </div>
            </div>
            <?php endif; ?>
        </div>
        <?php endif; ?>

        <?php /* ── 7. DATOS DE ENTREGA ── */ ?>
        <?php if ($d['requiere_envio']): ?>
        <div class="koux-card">
            <div class="koux-card-title"><span class="icon">📍</span> Datos de Entrega</div>
            <?php if ($direccion): ?>
            <div class="koux-data-row"><span class="key">Dirección</span> <strong><?php echo esc_html($direccion); ?></strong></div>
            <?php endif; ?>
            <?php if ($localidad): ?>
            <div class="koux-data-row"><span class="key">Localidad</span> <?php echo esc_html($localidad); ?></div>
            <?php endif; ?>
            <?php if ($cliente_phone): ?>
            <div class="koux-data-row"><span class="key">Teléfono</span> <?php echo esc_html($cliente_phone); ?></div>
            <?php endif; ?>
        </div>
        <?php endif; ?>

    <?php endif; /* fin wc_found */ ?>

    <p style="text-align:center;margin-top:24px;font-size:0.82rem;color:var(--koux-muted);">
        ¿Tenés dudas? Contactanos por WhatsApp o email.<br>
        <a href="<?php echo esc_url(home_url('/')); ?>" style="color:var(--koux-primary);">← Volver a la tienda</a>
    </p>

</div>

</body>
</html>
<?php
