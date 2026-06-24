<?php
/**
 * Koux Invoice Admin — Admin UI for the Invoice Automation module.
 *
 * Provides:
 *   - Dashboard tab with overview stats
 *   - IMAP accounts CRUD
 *   - Automation rules CRUD
 *   - Invoice queue viewer
 *   - Settings (API keys)
 *
 * @package KouxFlexible_WC_Integration
 */

if (!defined('ABSPATH')) {
    exit;
}

class Koux_Invoice_Admin {

    /**
     * Register admin hooks.
     */
    public static function init() {
        add_action('admin_menu', [__CLASS__, 'add_admin_menu'], 20);
        add_action('admin_post_koux_imap_save', [__CLASS__, 'handle_imap_save']);
        add_action('admin_post_koux_imap_delete', [__CLASS__, 'handle_imap_delete']);
        add_action('admin_post_koux_rule_save', [__CLASS__, 'handle_rule_save']);
        add_action('admin_post_koux_rule_delete', [__CLASS__, 'handle_rule_delete']);
        add_action('admin_post_koux_invoice_retry', [__CLASS__, 'handle_retry']);
        add_action('admin_post_koux_process_prompt', [__CLASS__, 'handle_process_prompt']);
        add_action('admin_post_koux_invoice_manual_upload', [__CLASS__, 'handle_manual_upload']);
        add_action('admin_enqueue_scripts', [__CLASS__, 'enqueue_styles']);
    }

    /**
     * Hook into existing admin — no separate menu needed.
     * The invoice tabs are added directly to the existing Koux Flexible Sync page.
     */
    public static function add_admin_menu() {
        // No-op: tabs are integrated into the main plugin's render_page()
    }

    /**
     * Enqueue admin styles.
     */
    public static function enqueue_styles($hook) {
        if (strpos($hook, 'koux-invoices') === false) {
            return;
        }
        echo '<style>
            .koux-admin-wrap { max-width:1200px; }
            .koux-admin-wrap .form-table th { width:200px; }
            .koux-status-badge {
                display:inline-block; padding:2px 8px; border-radius:3px;
                font-size:11px; font-weight:600;
            }
            .koux-status-pending { background:#fef3c7; color:#92400e; }
            .koux-status-processing { background:#dbeafe; color:#1e40af; }
            .koux-status-done { background:#d1fae5; color:#065f46; }
            .koux-status-error { background:#fce4ec; color:#c62828; }
            .koux-status-skipped { background:#f3f4f6; color:#6b7280; }
            .koux-dashboard-card {
                background:#fff; border:1px solid #e5e7eb; border-radius:8px;
                padding:16px; margin-bottom:16px; display:inline-block;
                min-width:200px; margin-right:12px;
            }
            .koux-dashboard-card h3 { margin:0 0 8px 0; font-size:14px; color:#6b7280; }
            .koux-dashboard-card .value { font-size:28px; font-weight:700; color:#111827; }
            .koux-dashboard-card .sub { font-size:12px; color:#9ca3af; }
            .koux-nav-tab-wrapper { margin-bottom:16px; }
        </style>';
    }

    /**
     * Render the main admin page.
     */
    public static function render_page() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        $tab = sanitize_text_field($_GET['tab'] ?? 'dashboard');
        ?>
        <div class="wrap koux-admin-wrap">
            <h1>Facturas y Pagos</h1>

            <nav class="nav-tab-wrapper koux-nav-tab-wrapper">
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=dashboard"
                   class="nav-tab <?php echo $tab === 'dashboard' ? 'nav-tab-active' : ''; ?>">
                   📊 Dashboard</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=emails"
                   class="nav-tab <?php echo $tab === 'emails' ? 'nav-tab-active' : ''; ?>">
                   📧 Emails</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=rules"
                   class="nav-tab <?php echo $tab === 'rules' ? 'nav-tab-active' : ''; ?>">
                   ⚙️ Reglas</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=prompt"
                   class="nav-tab <?php echo $tab === 'prompt' ? 'nav-tab-active' : ''; ?>">
                   🤖 Prompt</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue"
                   class="nav-tab <?php echo $tab === 'queue' ? 'nav-tab-active' : ''; ?>">
                   📄 Cola de Facturas</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=payments"
                   class="nav-tab <?php echo $tab === 'payments' ? 'nav-tab-active' : ''; ?>">
                   💳 Órdenes de Pago</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=settings"
                   class="nav-tab <?php echo $tab === 'settings' ? 'nav-tab-active' : ''; ?>">
                   🔧 Configuración</a>
            </nav>

            <?php
            switch ($tab) {
                case 'emails':
                    self::render_emails_tab();
                    break;
                case 'rules':
                    self::render_rules_tab();
                    break;
                case 'prompt':
                    self::render_prompt_tab();
                    break;
                case 'queue':
                    self::render_queue_tab();
                    break;
                case 'payments':
                    self::render_payments_tab();
                    break;
                case 'settings':
                    self::render_settings_tab();
                    break;
                default:
                    self::render_dashboard_tab();
                    break;
            }
            ?>
        </div>
        <?php
    }

    /**
     * Render invoice admin content inline (integrated into main plugin page).
     * No <h1>/<nav> wrapper — those come from the main plugin's render_page().
     */
    public static function render_inline_page() {
        if (!current_user_can('manage_woocommerce')) {
            return;
        }

        $base_url = 'admin.php?page=koux-flexible-sync&tab=invoices';
        $tab = sanitize_text_field($_GET['invoice_tab'] ?? 'dashboard');
        $processed = get_transient('koux_prompt_result');
        delete_transient('koux_prompt_result');
        ?>
        <div class="koux-admin-wrap" style="margin-top:10px;">
            <?php if ($processed): ?>
            <div class="notice notice-<?php echo $processed['ok'] ? 'success' : 'warning'; ?> is-dismissible">
                <p><strong>✅ Procesadas: <?php echo intval($processed['parsed']); ?></strong>
                <?php if (!empty($processed['errors'])): ?>
                    | ⚠️ Errores: <?php echo intval($processed['errors']); ?>
                <?php endif; ?></p>
            </div>
            <?php endif; ?>

            <nav class="nav-tab-wrapper" style="margin-bottom:16px;">
                <a href="<?php echo $base_url; ?>&invoice_tab=dashboard"
                   class="nav-tab <?php echo $tab === 'dashboard' ? 'nav-tab-active' : ''; ?>">
                   📊 Dashboard</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=emails"
                   class="nav-tab <?php echo $tab === 'emails' ? 'nav-tab-active' : ''; ?>">
                   📧 Emails</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=rules"
                   class="nav-tab <?php echo $tab === 'rules' ? 'nav-tab-active' : ''; ?>">
                   ⚙️ Reglas</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=prompt"
                   class="nav-tab <?php echo $tab === 'prompt' ? 'nav-tab-active' : ''; ?>">
                   🤖 Prompt</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=queue"
                   class="nav-tab <?php echo $tab === 'queue' ? 'nav-tab-active' : ''; ?>">
                   📄 Cola</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=payments"
                   class="nav-tab <?php echo $tab === 'payments' ? 'nav-tab-active' : ''; ?>">
                   💳 Pagos</a>
                <a href="<?php echo $base_url; ?>&invoice_tab=settings"
                   class="nav-tab <?php echo $tab === 'settings' ? 'nav-tab-active' : ''; ?>">
                   🔧 Config</a>
            </nav>

            <?php
            switch ($tab) {
                case 'emails':
                    self::render_emails_tab();
                    break;
                case 'rules':
                    self::render_rules_tab();
                    break;
                case 'prompt':
                    self::render_prompt_tab();
                    break;
                case 'queue':
                    self::render_queue_tab();
                    break;
                case 'payments':
                    self::render_payments_tab();
                    break;
                case 'settings':
                    self::render_settings_tab();
                    break;
                default:
                    self::render_dashboard_tab();
                    break;
            }
            ?>
        </div>
        <?php
    }

    // ═══════════════════════════════════════════════════════════
    //  DASHBOARD TAB
    // ═══════════════════════════════════════════════════════════

    private static function render_dashboard_tab() {
        global $wpdb;
        $queue_table = $wpdb->prefix . 'koux_invoice_queue';
        $imap_table = $wpdb->prefix . 'koux_imap_accounts';

        // Stats
        $total_processed = $wpdb->get_var("SELECT COUNT(*) FROM {$queue_table} WHERE status = 'done'");
        $total_pending = $wpdb->get_var("SELECT COUNT(*) FROM {$queue_table} WHERE status IN ('pending','processing')");
        $total_errors = $wpdb->get_var("SELECT COUNT(*) FROM {$queue_table} WHERE status = 'error'");
        $active_accounts = $wpdb->get_var("SELECT COUNT(*) FROM {$imap_table} WHERE is_active = 1");

        // Payment stats
        $pending_payments = get_posts([
            'post_type'      => 'koux_payment',
            'posts_per_page' => -1,
            'meta_key'       => '_koux_payment_status',
            'meta_value'     => 'pending',
            'fields'         => 'ids',
        ]);
        $overdue_payments = get_posts([
            'post_type'      => 'koux_payment',
            'posts_per_page' => -1,
            'meta_key'       => '_koux_payment_status',
            'meta_value'     => 'overdue',
            'fields'         => 'ids',
        ]);

        // Last processed
        $last_processed = $wpdb->get_row("SELECT * FROM {$queue_table} WHERE status = 'done' ORDER BY processed_at DESC LIMIT 1");
        ?>
        <div style="margin-top:16px;">
            <div class="koux-dashboard-card">
                <h3>Cuentas IMAP Activas</h3>
                <div class="value"><?php echo intval($active_accounts); ?></div>
                <div class="sub">configuradas</div>
            </div>
            <div class="koux-dashboard-card">
                <h3>Facturas Procesadas</h3>
                <div class="value"><?php echo intval($total_processed); ?></div>
                <div class="sub">exitosas</div>
            </div>
            <div class="koux-dashboard-card">
                <h3>Pendientes / Errores</h3>
                <div class="value" style="<?php echo $total_errors > 0 ? 'color:#dc2626;' : ''; ?>">
                    <?php echo intval($total_pending); ?> / <?php echo intval($total_errors); ?>
                </div>
                <div class="sub">en cola</div>
            </div>
            <div class="koux-dashboard-card">
                <h3>Pagos Pendientes</h3>
                <div class="value"><?php echo count($pending_payments); ?></div>
                <div class="sub" style="<?php echo count($overdue_payments) > 0 ? 'color:#dc2626;' : ''; ?>">
                    <?php echo count($overdue_payments); ?> vencidos
                </div>
            </div>

            <?php if ($last_processed): ?>
            <div style="margin-top:24px; padding:16px; background:#f9fafb; border-radius:8px;">
                <h3>Última factura procesada</h3>
                <p><strong>De:</strong> <?php echo esc_html($last_processed->email_from); ?></p>
                <p><strong>Asunto:</strong> <?php echo esc_html($last_processed->email_subject); ?></p>
                <p><strong>Fecha:</strong> <?php echo esc_html($last_processed->email_date); ?></p>
                <p><strong>Tipo:</strong> <?php echo esc_html($last_processed->invoice_type ?: 'N/A'); ?></p>
                <p><strong>Procesado:</strong> <?php echo esc_html($last_processed->processed_at); ?></p>
            </div>
            <?php endif; ?>
        </div>
        <?php
    }

    // ═══════════════════════════════════════════════════════════
    //  EMAILS TAB (IMAP Accounts CRUD)
    // ═══════════════════════════════════════════════════════════

    private static function render_emails_tab() {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_imap_accounts';

        // Handle edit mode
        $edit_id = intval($_GET['edit'] ?? 0);
        if ($edit_id) {
            $account = $wpdb->get_row($wpdb->prepare("SELECT * FROM {$table} WHERE id = %d", $edit_id));
            if ($account) {
                self::render_imap_form($account);
                return;
            }
        }

        // Show add form
        if (!empty($_GET['add'])) {
            self::render_imap_form();
            return;
        }

        // List accounts
        $accounts = $wpdb->get_results("SELECT * FROM {$table} ORDER BY name ASC");
        ?>
        <div style="margin-top:16px;">
            <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=emails&add=1" class="button button-primary">
                + Añadir Cuenta IMAP
            </a>

            <table class="widefat striped" style="margin-top:16px;">
                <thead>
                    <tr>
                        <th>Nombre</th>
                        <th>Host</th>
                        <th>Usuario</th>
                        <th>Activo</th>
                        <th>Última Conexión</th>
                        <th>Error</th>
                        <th>Acciones</th>
                    </tr>
                </thead>
                <tbody>
                    <?php if (empty($accounts)): ?>
                    <tr><td colspan="7">No hay cuentas IMAP configuradas.</td></tr>
                    <?php else: ?>
                        <?php foreach ($accounts as $a): ?>
                        <tr>
                            <td><?php echo esc_html($a->name); ?></td>
                            <td><?php echo esc_html($a->host); ?>:<?php echo esc_html($a->port); ?></td>
                            <td><?php echo esc_html($a->username); ?></td>
                            <td><?php echo $a->is_active ? '✅' : '❌'; ?></td>
                            <td><?php echo esc_html($a->last_connected_at ?: '—'); ?></td>
                            <td style="color:<?php echo $a->last_error ? '#dc2626' : '#6b7280'; ?>;max-width:200px;overflow:hidden;">
                                <?php echo esc_html($a->last_error ?: '—'); ?>
                            </td>
                            <td>
                                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=emails&edit=<?php echo $a->id; ?>" class="button button-small">✏️</a>
                                <form method="post" action="<?php echo admin_url('admin-post.php'); ?>" style="display:inline;">
                                    <input type="hidden" name="action" value="koux_imap_delete" />
                                    <input type="hidden" name="id" value="<?php echo $a->id; ?>" />
                                    <?php wp_nonce_field('koux_imap_delete_' . $a->id, 'koux_imap_delete_nonce'); ?>
                                    <button type="submit" class="button button-small" onclick="return confirm('¿Eliminar esta cuenta?')">🗑️</button>
                                </form>
                            </td>
                        </tr>
                        <?php endforeach; ?>
                    <?php endif; ?>
                </tbody>
            </table>
        </div>
        <?php
    }

    /**
     * Render IMAP account form (add/edit).
     */
    private static function render_imap_form($account = null) {
        $is_edit = $account !== null;
        ?>
        <div style="margin-top:16px; max-width:600px;">
            <h2><?php echo $is_edit ? 'Editar Cuenta IMAP' : 'Añadir Cuenta IMAP'; ?></h2>

            <form method="post" action="<?php echo admin_url('admin-post.php'); ?>">
                <input type="hidden" name="action" value="koux_imap_save" />
                <?php if ($is_edit): ?>
                    <input type="hidden" name="id" value="<?php echo $account->id; ?>" />
                <?php endif; ?>
                <?php wp_nonce_field('koux_imap_save', 'koux_imap_nonce'); ?>

                <table class="form-table">
                    <tr>
                        <th><label for="name">Nombre</label></th>
                        <td><input type="text" name="name" id="name" value="<?php echo $is_edit ? esc_attr($account->name) : ''; ?>" class="regular-text" required placeholder="Ej: Facturas Edesur" /></td>
                    </tr>
                    <tr>
                        <th><label for="host">Host IMAP</label></th>
                        <td><input type="text" name="host" id="host" value="<?php echo $is_edit ? esc_attr($account->host) : ''; ?>" class="regular-text" required placeholder="imap.edesur.com" /></td>
                    </tr>
                    <tr>
                        <th><label for="port">Puerto</label></th>
                        <td><input type="number" name="port" id="port" value="<?php echo $is_edit ? esc_attr($account->port) : '993'; ?>" class="small-text" required /></td>
                    </tr>
                    <tr>
                        <th><label for="flags">Flags</label></th>
                        <td><input type="text" name="flags" id="flags" value="<?php echo $is_edit ? esc_attr($account->flags) : '/imap/ssl/novalidate-cert'; ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th><label for="username">Usuario</label></th>
                        <td><input type="text" name="username" id="username" value="<?php echo $is_edit ? esc_attr($account->username) : ''; ?>" class="regular-text" required /></td>
                    </tr>
                    <tr>
                        <th><label for="password">Contraseña</label></th>
                        <td>
                            <input type="password" name="password" id="password" class="regular-text" autocomplete="off" <?php echo $is_edit ? 'placeholder="(dejar vacío para mantener actual)"' : 'required'; ?> />
                            <?php if ($is_edit): ?>
                                <p class="description">Dejar vacío para mantener la contraseña actual.</p>
                            <?php endif; ?>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="folder">Carpeta</label></th>
                        <td><input type="text" name="folder" id="folder" value="<?php echo $is_edit ? esc_attr($account->folder) : 'INBOX'; ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th><label for="processed_folder">Mover a carpeta</label></th>
                        <td>
                            <input type="text" name="processed_folder" id="processed_folder" value="<?php echo $is_edit ? esc_attr($account->processed_folder) : ''; ?>" class="regular-text" placeholder="INBOX.Procesadas" />
                            <p class="description">Los emails procesados se moverán a esta carpeta. Vacío = no mover.</p>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="process_from_date">Procesar desde</label></th>
                        <td><input type="date" name="process_from_date" id="process_from_date" value="<?php echo $is_edit && $account->process_from_date ? esc_attr($account->process_from_date) : ''; ?>" /></td>
                    </tr>
                    <tr>
                        <th>Activo</th>
                        <td><input type="checkbox" name="is_active" id="is_active" value="1" <?php checked($is_edit ? $account->is_active : true); ?> /></td>
                    </tr>
                </table>

                <p class="submit">
                    <button type="submit" class="button button-primary"><?php echo $is_edit ? 'Actualizar' : 'Crear Cuenta'; ?></button>
                    <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=emails" class="button">Cancelar</a>
                </p>
            </form>
        </div>
        <?php
    }

    /**
     * Handle IMAP save action.
     */
    public static function handle_imap_save() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }
        check_admin_referer('koux_imap_save', 'koux_imap_nonce');

        global $wpdb;
        $table = $wpdb->prefix . 'koux_imap_accounts';

        $id = intval($_POST['id'] ?? 0);
        $password = $_POST['password'] ?? '';

        $data = [
            'name'              => sanitize_text_field($_POST['name']),
            'host'              => sanitize_text_field($_POST['host']),
            'port'              => intval($_POST['port']),
            'flags'             => sanitize_text_field($_POST['flags']),
            'username'          => sanitize_text_field($_POST['username']),
            'folder'            => sanitize_text_field($_POST['folder']),
            'processed_folder'  => sanitize_text_field($_POST['processed_folder'] ?? ''),
            'is_active'         => !empty($_POST['is_active']) ? 1 : 0,
            'process_from_date' => sanitize_text_field($_POST['process_from_date'] ?? ''),
        ];

        if (!empty($password)) {
            $data['password_encrypted'] = Koux_IMAP_Email::encrypt($password);
        }

        if ($id) {
            if (empty($data['password_encrypted'])) {
                unset($data['password_encrypted']);
            }
            $wpdb->update($table, $data, ['id' => $id]);
        } else {
            if (empty($data['password_encrypted'])) {
                wp_die('La contraseña es requerida.');
            }
            $wpdb->insert($table, $data);
        }

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=emails&saved=1'));
        exit;
    }

    /**
     * Handle IMAP delete action.
     */
    public static function handle_imap_delete() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        $id = intval($_POST['id'] ?? 0);
        check_admin_referer('koux_imap_delete_' . $id, 'koux_imap_delete_nonce');

        global $wpdb;
        $table = $wpdb->prefix . 'koux_imap_accounts';
        $wpdb->delete($table, ['id' => $id]);

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=emails&deleted=1'));
        exit;
    }

    // ═══════════════════════════════════════════════════════════
    //  RULES TAB (Automation Rules CRUD)
    // ═══════════════════════════════════════════════════════════

    private static function render_rules_tab() {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_email_rules';

        $edit_id = intval($_GET['edit'] ?? 0);
        if ($edit_id) {
            $rule = $wpdb->get_row($wpdb->prepare("SELECT * FROM {$table} WHERE id = %d", $edit_id));
            if ($rule) {
                self::render_rule_form($rule);
                return;
            }
        }

        if (!empty($_GET['add'])) {
            self::render_rule_form();
            return;
        }

        $rules = $wpdb->get_results("SELECT * FROM {$table} ORDER BY priority ASC");
        ?>
        <div style="margin-top:16px;">
            <p class="description">Define reglas para automatizar el procesamiento según el dominio del remitente. Si una regla tiene tipo "auto", DeepSeek clasificará automáticamente.</p>
            <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=rules&add=1" class="button button-primary">+ Añadir Regla</a>

            <table class="widefat striped" style="margin-top:16px;">
                <thead>
                    <tr>
                        <th>Nombre</th>
                        <th>Dominio</th>
                        <th>Tipo</th>
                        <th>Servicio</th>
                        <th>Recurrente</th>
                        <th>Prioridad</th>
                        <th>Activo</th>
                        <th>Acciones</th>
                    </tr>
                </thead>
                <tbody>
                    <?php if (empty($rules)): ?>
                    <tr><td colspan="8">No hay reglas configuradas.</td></tr>
                    <?php else: ?>
                        <?php foreach ($rules as $r): ?>
                        <tr>
                            <td><?php echo esc_html($r->rule_name); ?></td>
                            <td><?php echo esc_html($r->email_domain); ?></td>
                            <td><?php echo esc_html($r->invoice_type); ?></td>
                            <td><?php echo esc_html($r->service_type ?: '—'); ?></td>
                            <td><?php echo $r->is_recurring ? '✅' : '❌'; ?></td>
                            <td><?php echo intval($r->priority); ?></td>
                            <td><?php echo $r->is_active ? '✅' : '❌'; ?></td>
                            <td>
                                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=rules&edit=<?php echo $r->id; ?>" class="button button-small">✏️</a>
                                <form method="post" action="<?php echo admin_url('admin-post.php'); ?>" style="display:inline;">
                                    <input type="hidden" name="action" value="koux_rule_delete" />
                                    <input type="hidden" name="id" value="<?php echo $r->id; ?>" />
                                    <?php wp_nonce_field('koux_rule_delete_' . $r->id, 'koux_rule_delete_nonce'); ?>
                                    <button type="submit" class="button button-small" onclick="return confirm('¿Eliminar esta regla?')">🗑️</button>
                                </form>
                            </td>
                        </tr>
                        <?php endforeach; ?>
                    <?php endif; ?>
                </tbody>
            </table>
        </div>
        <?php
    }

    private static function render_rule_form($rule = null) {
        $is_edit = $rule !== null;
        ?>
        <div style="margin-top:16px; max-width:600px;">
            <h2><?php echo $is_edit ? 'Editar Regla' : 'Añadir Regla'; ?></h2>

            <form method="post" action="<?php echo admin_url('admin-post.php'); ?>">
                <input type="hidden" name="action" value="koux_rule_save" />
                <?php if ($is_edit): ?>
                    <input type="hidden" name="id" value="<?php echo $rule->id; ?>" />
                <?php endif; ?>
                <?php wp_nonce_field('koux_rule_save', 'koux_rule_nonce'); ?>

                <table class="form-table">
                    <tr>
                        <th><label for="rule_name">Nombre de la regla</label></th>
                        <td><input type="text" name="rule_name" id="rule_name" value="<?php echo $is_edit ? esc_attr($rule->rule_name) : ''; ?>" class="regular-text" required placeholder="Ej: Edesur - Factura de Luz" /></td>
                    </tr>
                    <tr>
                        <th><label for="email_domain">Dominio del remitente</label></th>
                        <td>
                            <input type="text" name="email_domain" id="email_domain" value="<?php echo $is_edit ? esc_attr($rule->email_domain) : ''; ?>" class="regular-text" required placeholder="edesur.com.ar" />
                            <p class="description">Coincide con el dominio del email (ej: edesur.com.ar, facturas.mercadolibre.com)</p>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="subject_match">Coincidencia en asunto (opcional)</label></th>
                        <td><input type="text" name="subject_match" id="subject_match" value="<?php echo $is_edit ? esc_attr($rule->subject_match) : ''; ?>" class="regular-text" placeholder="Factura|Comprobante" /></td>
                    </tr>
                    <tr>
                        <th><label for="invoice_type">Tipo de factura</label></th>
                        <td>
                            <select name="invoice_type" id="invoice_type">
                                <option value="auto" <?php selected($is_edit ? $rule->invoice_type : 'auto', 'auto'); ?>>Auto-detectar con IA</option>
                                <option value="service" <?php selected($is_edit ? $rule->invoice_type : '', 'service'); ?>>Servicio</option>
                                <option value="supplier" <?php selected($is_edit ? $rule->invoice_type : '', 'supplier'); ?>>Proveedor/Insumo</option>
                            </select>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="service_type">Tipo de servicio</label></th>
                        <td>
                            <select name="service_type" id="service_type">
                                <option value="">— No aplica / Auto —</option>
                                <option value="luz" <?php selected($is_edit ? $rule->service_type : '', 'luz'); ?>>Luz / Electricidad</option>
                                <option value="internet" <?php selected($is_edit ? $rule->service_type : '', 'internet'); ?>>Internet</option>
                                <option value="gas" <?php selected($is_edit ? $rule->service_type : '', 'gas'); ?>>Gas</option>
                                <option value="agua" <?php selected($is_edit ? $rule->service_type : '', 'agua'); ?>>Agua</option>
                                <option value="alquiler" <?php selected($is_edit ? $rule->service_type : '', 'alquiler'); ?>>Alquiler</option>
                                <option value="telefono" <?php selected($is_edit ? $rule->service_type : '', 'telefono'); ?>>Teléfono</option>
                                <option value="otro" <?php selected($is_edit ? $rule->service_type : '', 'otro'); ?>>Otro</option>
                            </select>
                        </td>
                    </tr>
                    <tr>
                        <th>Es gasto recurrente?</th>
                        <td><input type="checkbox" name="is_recurring" value="1" <?php checked($is_edit ? $rule->is_recurring : true); ?> /></td>
                    </tr>
                    <tr>
                        <th><label for="action_on_process">Acción al procesar</label></th>
                        <td>
                            <select name="action_on_process" id="action_on_process">
                                <option value="register" <?php selected($is_edit ? $rule->action_on_process : 'register', 'register'); ?>>Solo registrar</option>
                                <option value="register_and_pay" <?php selected($is_edit ? $rule->action_on_process : '', 'register_and_pay'); ?>>Registrar y marcar como pagado</option>
                            </select>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="priority">Prioridad</label></th>
                        <td><input type="number" name="priority" id="priority" value="<?php echo $is_edit ? esc_attr($rule->priority) : '10'; ?>" class="small-text" />(menor = mayor prioridad)</td>
                    </tr>
                    <tr>
                        <th>Activo</th>
                        <td><input type="checkbox" name="is_active" value="1" <?php checked($is_edit ? $rule->is_active : true); ?> /></td>
                    </tr>
                </table>

                <p class="submit">
                    <button type="submit" class="button button-primary"><?php echo $is_edit ? 'Actualizar' : 'Crear Regla'; ?></button>
                    <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=rules" class="button">Cancelar</a>
                </p>
            </form>
        </div>
        <?php
    }

    public static function handle_rule_save() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }
        check_admin_referer('koux_rule_save', 'koux_rule_nonce');

        global $wpdb;
        $table = $wpdb->prefix . 'koux_email_rules';

        $id = intval($_POST['id'] ?? 0);
        $data = [
            'rule_name'       => sanitize_text_field($_POST['rule_name']),
            'email_domain'    => sanitize_text_field($_POST['email_domain']),
            'subject_match'   => sanitize_text_field($_POST['subject_match'] ?? ''),
            'invoice_type'    => sanitize_text_field($_POST['invoice_type'] ?? 'auto'),
            'service_type'    => sanitize_text_field($_POST['service_type'] ?? ''),
            'is_recurring'    => !empty($_POST['is_recurring']) ? 1 : 0,
            'action_on_process' => sanitize_text_field($_POST['action_on_process'] ?? 'register'),
            'priority'        => intval($_POST['priority'] ?? 10),
            'is_active'       => !empty($_POST['is_active']) ? 1 : 0,
        ];

        if ($id) {
            $wpdb->update($table, $data, ['id' => $id]);
        } else {
            $wpdb->insert($table, $data);
        }

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=rules&saved=1'));
        exit;
    }

    public static function handle_rule_delete() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        $id = intval($_POST['id'] ?? 0);
        check_admin_referer('koux_rule_delete_' . $id, 'koux_rule_delete_nonce');

        global $wpdb;
        $table = $wpdb->prefix . 'koux_email_rules';
        $wpdb->delete($table, ['id' => $id]);

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=rules&deleted=1'));
        exit;
    }

    // ═══════════════════════════════════════════════════════════
    //  PROMPT TAB (Batch Generator + Manual JSON Processor)
    // ═══════════════════════════════════════════════════════════

    private static function render_prompt_tab() {
        $pg = new Koux_Prompt_Generator();
        $step = sanitize_text_field($_GET['step'] ?? 'select');
        $processed = get_transient('koux_prompt_result');
        delete_transient('koux_prompt_result');
        ?>
        <div style="margin-top:16px;">
            <h2>🤖 Procesamiento Manual por Lote</h2>
            <p class="description">
                Este asistente te permite procesar VARIAS facturas en UNA sola llamada a cualquier IA.
                <strong>No necesitas API Key</strong> — generamos el prompt, lo copias a tu IA favorita,
                y pegas el JSON resultado. El plugin lo procesa automáticamente.
            </p>

            <?php if ($processed): ?>
            <div class="notice notice-<?php echo $processed['ok'] ? 'success' : 'warning'; ?>">
                <p>
                    <strong>✅ Procesadas: <?php echo intval($processed['parsed']); ?></strong>
                    <?php if (!empty($processed['errors'])): ?>
                        | ⚠️ Errores: <?php echo intval($processed['errors']); ?>
                    <?php endif; ?>
                </p>
                <?php if (!empty($processed['results'])): ?>
                <table class="widefat striped" style="max-width:700px;">
                    <thead><tr><th>#</th><th>Tipo</th><th>Comprobante ID</th><th>Pago ID</th></tr></thead>
                    <tbody>
                        <?php foreach ($processed['results'] as $r): ?>
                        <tr>
                            <td><?php echo esc_html($r['id_ref']); ?></td>
                            <td><?php echo esc_html($r['tipo']); ?></td>
                            <td><?php echo esc_html($r['comprobante_id'] ?? '—'); ?></td>
                            <td><?php echo esc_html($r['payment_id'] ?? '—'); ?></td>
                        </tr>
                        <?php endforeach; ?>
                    </tbody>
                </table>
                <?php endif; ?>
                <?php if (!empty($processed['error_details'])): ?>
                <p><strong>Detalles de errores:</strong></p>
                <ul>
                    <?php foreach ($processed['error_details'] as $e): ?>
                    <li>#<?php echo esc_html($e['id_ref']); ?>: <?php echo esc_html($e['error']); ?></li>
                    <?php endforeach; ?>
                </ul>
                <?php endif; ?>
            </div>
            <?php endif; ?>

            <?php if ($step === 'select'): ?>
                <?php self::render_prompt_step_select($pg); ?>
            <?php elseif ($step === 'generate'): ?>
                <?php self::render_prompt_step_generate($pg); ?>
            <?php elseif ($step === 'process'): ?>
                <?php self::render_prompt_step_process(); ?>
            <?php endif; ?>
        </div>
        <?php
    }

    /**
     * Step 1: Select queue items to process.
     */
    private static function render_prompt_step_select($pg) {
        global $wpdb;
        $queue_table = $wpdb->prefix . 'koux_invoice_queue';

        $pending = $wpdb->get_results(
            "SELECT q.*, COALESCE(r.rule_name, '') as rule_name
             FROM {$queue_table} q
             LEFT JOIN {$wpdb->prefix}koux_email_rules r ON r.id = q.matched_rule_id
             WHERE q.status IN ('pending', 'error')
             ORDER BY q.created_at ASC
             LIMIT 50"
        );

        if (empty($pending)) {
            echo '<div class="notice notice-info"><p>No hay facturas pendientes en la cola. Sube facturas manualmente para procesarlas.</p></div>';

            // Manual upload form
            self::render_manual_upload_form();
            return;
        }

        ?>
        <form method="get" action="">
            <input type="hidden" name="page" value="koux-invoices" />
            <input type="hidden" name="tab" value="prompt" />
            <input type="hidden" name="step" value="generate" />

            <h3>1. Seleccioná las facturas a procesar</h3>
            <table class="widefat striped">
                <thead>
                    <tr>
                        <th><input type="checkbox" id="koux-select-all" checked /></th>
                        <th>ID</th>
                        <th>Remitente</th>
                        <th>Asunto</th>
                        <th>Regla</th>
                        <th>Estado</th>
                        <th>Fecha</th>
                    </tr>
                </thead>
                <tbody>
                    <?php foreach ($pending as $item): ?>
                    <tr>
                        <td><input type="checkbox" name="items[]" value="<?php echo $item->id; ?>" checked /></td>
                        <td><?php echo $item->id; ?></td>
                        <td><?php echo esc_html($item->email_from ?: '—'); ?></td>
                        <td><?php echo esc_html(mb_substr($item->email_subject, 0, 60)); ?></td>
                        <td><?php echo esc_html($item->rule_name ?: '—'); ?></td>
                        <td><span class="koux-status-badge koux-status-<?php echo esc_attr($item->status); ?>"><?php echo esc_html($item->status); ?></span></td>
                        <td><?php echo esc_html($item->created_at); ?></td>
                    </tr>
                    <?php endforeach; ?>
                </tbody>
            </table>

            <p class="description" style="margin-top:8px;">
                También puedes <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=prompt&step=process">subir JSON manualmente</a>
                sin usar la cola de facturas.
            </p>

            <p class="submit">
                <button type="submit" class="button button-primary">➡️ Generar Prompt (siguiente paso)</button>
            </p>
        </form>
        <script>
        document.getElementById('koux-select-all')?.addEventListener('change', function() {
            document.querySelectorAll('input[name="items[]"]').forEach(cb => cb.checked = this.checked);
        });
        </script>
        <?php
    }

    /**
     * Step 2: Show the generated prompt + textarea for JSON.
     */
    private static function render_prompt_step_generate($pg) {
        $selected = $_GET['items'] ?? [];
        if (empty($selected) || !is_array($selected)) {
            echo '<div class="notice notice-error"><p>No seleccionaste ninguna factura.</p></div>';
            echo '<p><a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=prompt&step=select" class="button">← Volver</a></p>';
            return;
        }

        global $wpdb;
        $queue_table = $wpdb->prefix . 'koux_invoice_queue';
        $ids = array_map('intval', $selected);
        $placeholders = implode(',', array_fill(0, count($ids), '%d'));

        $items = $wpdb->get_results(
            $wpdb->prepare(
                "SELECT * FROM {$queue_table} WHERE id IN ({$placeholders})",
                ...$ids
            )
        );

        if (empty($items)) {
            echo '<div class="notice notice-error"><p>Facturas no encontradas.</p></div>';
            return;
        }

        $result = $pg->build_prompt($items);
        ?>
        <h3>2. Copiá este prompt a tu IA favorita</h3>
        <p class="description">
            <strong><?php echo $result['count']; ?> facturas</strong> en un solo prompt.
            Pegá este texto en ChatGPT, Claude, Gemini, DeepSeek, o cualquier IA.
            Ella te devolverá un JSON. Copiá ese JSON en el campo de abajo.
        </p>

        <textarea id="koux-prompt-output" style="width:100%; height:400px; font-family:monospace; font-size:12px; white-space:pre;"
        readonly><?php echo esc_textarea($result['prompt']); ?></textarea>

        <p>
            <button type="button" class="button" onclick="navigator.clipboard.writeText(document.getElementById('koux-prompt-output').value).then(()=>this.textContent='✅ Copiado!').catch(()=>alert('Copiá manualmente'))">
                📋 Copiar Prompt
            </button>
        </p>

        <hr />
        <h3>3. Pegá acá el JSON que te devolvió la IA</h3>
        <form method="post" action="<?php echo admin_url('admin-post.php'); ?>">
            <input type="hidden" name="action" value="koux_process_prompt" />
            <?php wp_nonce_field('koux_process_prompt', 'koux_process_nonce'); ?>
            <?php foreach ($ids as $id): ?>
                <input type="hidden" name="items[]" value="<?php echo $id; ?>" />
            <?php endforeach; ?>

            <textarea name="json_input" style="width:100%; height:300px; font-family:monospace; font-size:12px;"
            placeholder='Pegá acá el JSON que te devolvió la IA... Ejemplo:
    [
      {
        "id_ref": 1,
        "tipo_documento": "service_bill",
        "proveedor": "Edesur",
        "total": 5200.00,
        "fecha_vencimiento": "2026-07-15",
        "es_factura_luz": true,
        "consumo_kwh": 450
      }
    ]'></textarea>

            <p class="submit">
                <button type="submit" class="button button-primary">🚀 Procesar JSON</button>
            </p>
        </form>
        <?php
    }

    /**
     * Step "process": Upload JSON directly without queue items.
     */
    private static function render_prompt_step_process() {
        ?>
        <h3>📤 Subir JSON Manualmente</h3>
        <p class="description">
            Si ya tenés el JSON de la IA (de una sesión anterior, o querés procesar datos sin pasar por la cola),
            pegá el array JSON directamente acá. El plugin lo validará y escribirá en la base de datos.
        </p>

        <form method="post" action="<?php echo admin_url('admin-post.php'); ?>">
            <input type="hidden" name="action" value="koux_process_prompt" />
            <?php wp_nonce_field('koux_process_prompt', 'koux_process_nonce'); ?>
            <input type="hidden" name="manual_only" value="1" />

            <textarea name="json_input" style="width:100%; height:400px; font-family:monospace; font-size:12px;"
            placeholder='[
      {
        "id_ref": 1,
        "tipo_documento": "service_bill",
        "proveedor": "Edesur",
        "cuit_proveedor": "30-12345678-9",
        "tipo_comprobante": "Factura A",
        "punto_venta": 1,
        "numero_comprobante": 12345,
        "fecha_emision": "2026-06-01",
        "fecha_vencimiento": "2026-07-15",
        "total": 5200.00,
        "es_factura_luz": true,
        "consumo_kwh": 450
      },
      {
        "id_ref": 2,
        "tipo_documento": "supplier_invoice",
        "proveedor": "Cueros SA",
        "total": 15000.00,
        "items": [
          { "descripcion": "Cuero vacuno", "cantidad": 5, "unidad": "ROLLO", "precio_unitario": 3000.00, "subtotal": 15000.00 }
        ]
      }
    ]'></textarea>

            <p class="submit">
                <button type="submit" class="button button-primary">🚀 Procesar JSON</button>
            </p>
        </form>
        <?php
    }

    /**
     * Manual upload form (for adding invoices without IMAP).
     */
    private static function render_manual_upload_form() {
        ?>
        <hr />
        <h3>📤 Subir Facturas Manualmente</h3>
        <p class="description">Si no tenés configurado IMAP, podés pegar el texto de una factura directamente para que entre a la cola de procesamiento.</p>

        <form method="post" action="<?php echo admin_url('admin-post.php'); ?>">
            <input type="hidden" name="action" value="koux_invoice_manual_upload" />
            <?php wp_nonce_field('koux_manual_upload', 'koux_manual_upload_nonce'); ?>

            <table class="form-table">
                <tr>
                    <th><label for="manual_from">Remitente</label></th>
                    <td><input type="text" name="manual_from" id="manual_from" class="regular-text" placeholder="proveedor@ejemplo.com" /></td>
                </tr>
                <tr>
                    <th><label for="manual_subject">Asunto</label></th>
                    <td><input type="text" name="manual_subject" id="manual_subject" class="regular-text" placeholder="Factura Nro 12345" /></td>
                </tr>
                <tr>
                    <th><label for="manual_text">Texto extraído de la factura</label></th>
                    <td><textarea name="manual_text" id="manual_text" style="width:100%; height:200px;" required></textarea></td>
                </tr>
            </table>

            <p class="submit">
                <button type="submit" class="button button-primary">📥 Agregar a la cola</button>
            </p>
        </form>
        <?php
    }

    /**
     * Handle batch JSON processing.
     */
    public static function handle_process_prompt() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }
        check_admin_referer('koux_process_prompt', 'koux_process_nonce');

        $json_input = stripslashes($_POST['json_input'] ?? '');
        if (empty(trim($json_input))) {
            wp_die('El JSON está vacío.');
        }

        $pg = new Koux_Prompt_Generator();
        $result = $pg->process_batch_json($json_input);

        // Store result for display
        set_transient('koux_prompt_result', $result, 60);

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=prompt&step=select'));
        exit;
    }

    /**
     * Handle manual invoice upload (text only, no IMAP).
     */
    public static function handle_manual_upload() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }
        check_admin_referer('koux_manual_upload', 'koux_manual_upload_nonce');

        global $wpdb;
        $queue_table = $wpdb->prefix . 'koux_invoice_queue';

        $wpdb->insert($queue_table, [
            'email_from'    => sanitize_email($_POST['manual_from'] ?? 'manual@upload'),
            'email_subject' => sanitize_text_field($_POST['manual_subject'] ?? 'Subida manual'),
            'email_date'    => current_time('mysql'),
            'raw_text'      => sanitize_textarea_field($_POST['manual_text'] ?? ''),
            'status'        => 'pending',
        ]);

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=prompt&step=select&uploaded=1'));
        exit;
    }

    // ═══════════════════════════════════════════════════════════
    //  QUEUE TAB
    // ═══════════════════════════════════════════════════════════

    private static function render_queue_tab() {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_invoice_queue';

        $status_filter = sanitize_text_field($_GET['status'] ?? '');
        $where = '';
        if ($status_filter) {
            $where = $wpdb->prepare("WHERE status = %s", $status_filter);
        }

        $items = $wpdb->get_results(
            "SELECT * FROM {$table} {$where} ORDER BY created_at DESC LIMIT 100"
        );
        ?>
        <div style="margin-top:16px;">
            <div style="margin-bottom:12px;">
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue" class="button button-small <?php echo empty($status_filter) ? 'button-primary' : ''; ?>">Todas</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue&status=pending" class="button button-small <?php echo $status_filter === 'pending' ? 'button-primary' : ''; ?>">Pendientes</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue&status=done" class="button button-small <?php echo $status_filter === 'done' ? 'button-primary' : ''; ?>">Procesadas</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue&status=error" class="button button-small <?php echo $status_filter === 'error' ? 'button-primary' : ''; ?>">Errores</a>
                <a href="?page=koux-flexible-sync&tab=invoices&invoice_tab=queue&status=skipped" class="button button-small <?php echo $status_filter === 'skipped' ? 'button-primary' : ''; ?>">Omitidas</a>
            </div>

            <table class="widefat striped">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>De</th>
                        <th>Asunto</th>
                        <th>Archivo</th>
                        <th>Tipo</th>
                        <th>Estado</th>
                        <th>Fecha</th>
                        <th>Error</th>
                    </tr>
                </thead>
                <tbody>
                    <?php if (empty($items)): ?>
                    <tr><td colspan="8">No hay facturas en la cola.</td></tr>
                    <?php else: ?>
                        <?php foreach ($items as $item): ?>
                        <tr>
                            <td><?php echo $item->id; ?></td>
                            <td style="max-width:150px;overflow:hidden;"><?php echo esc_html($item->email_from); ?></td>
                            <td style="max-width:200px;overflow:hidden;"><?php echo esc_html($item->email_subject); ?></td>
                            <td><?php echo esc_html($item->attachment_filename ?: '—'); ?></td>
                            <td><?php echo esc_html($item->invoice_type ?: '—'); ?></td>
                            <td><span class="koux-status-badge koux-status-<?php echo esc_attr($item->status); ?>"><?php echo esc_html($item->status); ?></span></td>
                            <td><?php echo esc_html($item->created_at); ?></td>
                            <td style="max-width:150px;overflow:hidden;color:#dc2626;font-size:11px;">
                                <?php echo esc_html($item->error_message ?: ''); ?>
                            </td>
                        </tr>
                        <?php endforeach; ?>
                    <?php endif; ?>
                </tbody>
            </table>
        </div>
        <?php
    }

    // ═══════════════════════════════════════════════════════════
    //  PAYMENTS TAB
    // ═══════════════════════════════════════════════════════════

    private static function render_payments_tab() {
        // Use the CPT list table — just redirect to the standard WP list
        $edit_link = admin_url('edit.php?post_type=' . Koux_Payment_Manager::POST_TYPE);
        ?>
        <div style="margin-top:16px;">
            <p>Las órdenes de pago se gestionan desde la sección de WordPress:</p>
            <a href="<?php echo esc_url($edit_link); ?>" class="button button-primary">
                Ir a Órdenes de Pago →
            </a>
            <p class="description" style="margin-top:8px;">También puedes acceder desde el menú lateral: <strong>WooCommerce → Facturas y Pagos → 💳 Órdenes de Pago</strong></p>
        </div>
        <?php
    }

    // ═══════════════════════════════════════════════════════════
    //  SETTINGS TAB
    // ═══════════════════════════════════════════════════════════

    private static function render_settings_tab() {
        $opts = get_option('koux_wc_sync_options', []);
        ?>
        <div style="margin-top:16px; max-width:600px;">
            <h2>Configuración de APIs</h2>

            <form method="post" action="options.php">
                <?php settings_fields('koux_wc_sync'); ?>
                <?php wp_nonce_field('koux_invoice_settings', 'koux_invoice_settings_nonce'); ?>

                <table class="form-table">
                    <tr>
                        <th><label for="deepseek_api_key">DeepSeek API Key</label></th>
                        <td>
                            <input type="password" name="koux_wc_sync_options[deepseek_api_key]" id="deepseek_api_key"
                                   value="<?php echo esc_attr($opts['deepseek_api_key'] ?? ''); ?>" class="regular-text" autocomplete="off" />
                            <p class="description">API Key de DeepSeek (https://platform.deepseek.com)</p>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="stats_webhook_url">Stats Webhook URL (Django)</label></th>
                        <td>
                            <input type="url" name="koux_wc_sync_options[stats_webhook_url]" id="stats_webhook_url"
                                   value="<?php echo esc_attr($opts['stats_webhook_url'] ?? ''); ?>" class="regular-text" placeholder="https://koux.com.ar/api/webhooks/invoice-stats/" />
                            <p class="description">Endpoint en Django donde se enviarán las estadísticas mensuales.</p>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="stats_webhook_api_key">Stats Webhook API Key</label></th>
                        <td>
                            <input type="text" name="koux_wc_sync_options[stats_webhook_api_key]" id="stats_webhook_api_key"
                                   value="<?php echo esc_attr($opts['stats_webhook_api_key'] ?? ''); ?>" class="regular-text" />
                            <p class="description">(Opcional) API Key específica para el webhook. Si se deja vacío, usa la del price sync.</p>
                        </td>
                    </tr>
                    <tr>
                        <th><label for="stats_webhook_api_secret">Stats Webhook Secret</label></th>
                        <td>
                            <input type="password" name="koux_wc_sync_options[stats_webhook_api_secret]" id="stats_webhook_api_secret"
                                   value="<?php echo esc_attr($opts['stats_webhook_api_secret'] ?? ''); ?>" class="regular-text" autocomplete="off" />
                        </td>
                    </tr>
                    <tr>
                        <th><label for="invoice_temp_dir">Directorio temporal</label></th>
                        <td>
                            <input type="text" name="koux_wc_sync_options[invoice_temp_dir]" id="invoice_temp_dir"
                                   value="<?php echo esc_attr($opts['invoice_temp_dir'] ?? ''); ?>" class="regular-text" placeholder="(usar default)" />
                            <p class="description">Directorio para archivos temporales. Vacío = uploads_dir()/koux-invoices/</p>
                        </td>
                    </tr>
                </table>

                <?php submit_button('Guardar configuración'); ?>
            </form>

            <hr />

            <h2>Diagnóstico</h2>
            <table class="widefat striped" style="max-width:600px;">
                <tr>
                    <td>PHP IMAP Extension</td>
                    <td><?php echo extension_loaded('imap') ? '✅ Disponible' : '❌ No disponible'; ?></td>
                </tr>
                <tr>
                    <td>OpenSSL Extension</td>
                    <td><?php echo extension_loaded('openssl') ? '✅ Disponible' : '❌ No disponible'; ?></td>
                </tr>
                <tr>
                    <td>Conexión MySQL (Django)</td>
                    <td>
                        <?php
                        if (method_exists('KouxFlexible_WC_Integration', 'get_db_connection')) {
                            $conn = KouxFlexible_WC_Integration::get_db_connection();
                            echo $conn ? '✅ Conectado' : '❌ Sin conexión';
                        } else {
                            echo '⚠️ No disponible';
                        }
                        ?>
                    </td>
                </tr>
                <tr>
                    <td>WP-Cron: koux_invoice_cron</td>
                    <td><?php echo wp_next_scheduled('koux_invoice_cron') ? '✅ Programado' : '❌ No programado'; ?></td>
                </tr>
                <tr>
                    <td>WP-Cron: koux_stats_cron</td>
                    <td><?php echo wp_next_scheduled('koux_stats_cron') ? '✅ Programado' : '❌ No programado'; ?></td>
                </tr>
            </table>

            <form method="post" action="<?php echo admin_url('admin-post.php'); ?>" style="margin-top:16px;">
                <input type="hidden" name="action" value="koux_invoice_retry" />
                <?php wp_nonce_field('koux_invoice_retry', 'koux_invoice_retry_nonce'); ?>
                <button type="submit" class="button">🔄 Reprocesar facturas con error</button>
            </form>
        </div>
        <?php
    }

    /**
     * Handle retry action for errored invoices.
     */
    public static function handle_retry() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }
        check_admin_referer('koux_invoice_retry', 'koux_invoice_retry_nonce');

        global $wpdb;
        $queue_table = $wpdb->prefix . 'koux_invoice_queue';

        $wpdb->query(
            "UPDATE {$queue_table} SET status = 'pending', error_message = NULL
             WHERE status = 'error'"
        );

        wp_redirect(admin_url('admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=settings&retry=1'));
        exit;
    }
}
