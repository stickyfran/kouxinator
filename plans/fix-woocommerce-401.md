# Fix: WooCommerce HTTP 401 — "woocommerce_rest_cannot_view"

## Error observed

```
WooCommerce: Error listando pedidos WooCommerce: HTTP 401
{"code":"woocommerce_rest_cannot_view","message":"Lo siento, no puedes listar recursos.","data":{"status":401}}
```

**URL**: `https://localhost:8000/ventas/importaciones/woocommerce/`

---

## Root cause analysis

### The code path

```mermaid
flowchart TD
    A["GET /ventas/importaciones/woocommerce/"] --> B["woocommerce_orders_list<br/>ventas/import_views.py:59"]
    B --> C["WooConfig.from_db()<br/>integrations/woocommerce.py:33"]
    C --> D{"base_url in DB?"}
    D -->|Yes| E["Use DB credentials<br/>ConfiguracionIntegraciones"]
    D -->|No| F["Fallback to .env<br/>WooConfig.from_env()"]
    E --> G["list_orders(cfg, ...)<br/>integrations/woocommerce.py:107"]
    F --> G
    G --> H["requests.get with auth"]
    H --> I{"HTTP 200?"}
    I -->|Yes| J["Return orders list"]
    I -->|No| K["raise WooError with 401"]
```

### Auth mechanism (dual-mode)

[`integrations/woocommerce.py:59-68`](integrations/woocommerce.py:59) sends **both** auth methods if both are configured:

| Method | Fields | How sent | Code |
|--------|--------|----------|------|
| OAuth / Query Param | `consumer_key` + `consumer_secret` | Query string params | [`_params_kwargs`](integrations/woocommerce.py:65) |
| Basic Auth | `username` + `app_password` | `Authorization: Basic` header | [`_auth_kwargs`](integrations/woocommerce.py:59) |

This is a potential problem: if **both** pairs are stored in the DB and one is invalid, WooCommerce may reject the request because it tries one method and fails, or gets confused by mixed auth.

### Where credentials live

1. **Primary**: [`ConfiguracionIntegraciones`](produccion/models.py:1230) — singleton DB record (pk=1), editable at `/produccion/ajustes/` → "Integraciones Externas"
2. **Fallback**: `.env` file — [`WOO_BASE_URL`, `WOO_CONSUMER_KEY`, etc.](.env.example:27) — only used when DB `woo_base_url` is empty

The `.env` currently has all WooCommerce vars **commented out**, so credentials must be in the DB.

### The 401 means

`woocommerce_rest_cannot_view` is WooCommerce's own error code meaning:

- The API credentials **were accepted** (the request authenticated)
- But the authenticated user/API key **does not have `read` permission** on orders

This is NOT a "wrong password" error (that would be a different 401). This is specifically a **permissions** issue.

### Possible causes (ordered by likelihood)

1. **WooCommerce API keys have Read-only disabled** — The CK/CS pair was created with Write-only permissions, or the Read checkbox was unchecked later.
2. **Application Password user lacks capabilities** — The WP user whose Application Password is being used doesn't have `manage_woocommerce` or `read_private_shop_orders` capability.
3. **API keys were regenerated** — If keys were regenerated in WooCommerce, the old ones in Koux Flexible's DB are now invalid. WooCommerce returns `woocommerce_rest_cannot_view` for invalid keys in some versions.
4. **Mixed credentials** — Both consumer_key and username/app_password are stored, and one of the pairs is invalid, causing the request to fail even though the other is valid.

---

## Fix plan

### Step 1: Add a credential test/validation endpoint

Add a lightweight "test connection" function that:
- Tries to hit `/wp-json/wc/v3/orders?per_page=1` 
- Returns specific diagnostics about which auth method is being used
- Reports success/failure with clear messaging

**File**: [`integrations/woocommerce.py`](integrations/woocommerce.py)

```python
def test_connection(cfg: WooConfig) -> dict:
    """Test WooCommerce API connection. Returns {'ok': bool, 'message': str, 'auth_method': str}."""
    ...
```

**File**: [`ventas/import_views.py`](ventas/import_views.py) — add a view:

```python
@login_required
@permiso_required('ventas.crear')
def woocommerce_test_connection(request):
    ...
```

**File**: [`ventas/urls.py`](ventas/urls.py) — add route:

```python
path('importaciones/woocommerce/test/', import_views.woocommerce_test_connection, name='woocommerce_test_connection'),
```

### Step 2: Improve the error message in `woocommerce_orders_list`

Currently [`ventas/import_views.py:71`](ventas/import_views.py:71) just shows the raw error:

```python
messages.error(request, f'WooCommerce: {e}')
```

Change it to distinguish between common failure modes:

| HTTP status | WooCommerce code | Suggested message |
|-------------|-----------------|-------------------|
| 401 | `woocommerce_rest_cannot_view` | "Credenciales OK pero sin permisos de lectura. Revisá los permisos de la API Key en WooCommerce → Ajustes → API REST." |
| 401 | other | "Credenciales inválidas. Verificá Consumer Key/Secret o Username/App Password en Ajustes → Integraciones." |
| 404 | — | "URL base incorrecta. Verificá WOO_BASE_URL en Ajustes → Integraciones." |
| timeout | — | "No se pudo conectar con el servidor WooCommerce. Verificá la URL y conectividad." |

### Step 3: Add a "Test Connection" button to the UI

Add a button in the WooCommerce import page and/or the Ajustes → Integraciones section that calls the test endpoint and shows a success/error message with actionable guidance.

**File**: [`templates/ventas/importaciones_woocommerce.html`](templates/ventas/importaciones_woocommerce.html)

### Step 4: Fix potential mixed-auth issue

In [`integrations/woocommerce.py`](integrations/woocommerce.py), the `_auth_kwargs` and `_params_kwargs` are both always applied. This means if someone configures both consumer_key AND username/app_password, both are sent simultaneously.

**Recommendation**: Add a priority system — if `consumer_key` and `consumer_secret` are set, use ONLY OAuth (query params). If only `username` and `app_password` are set, use ONLY Basic Auth. Don't mix them.

```python
def _build_auth(cfg: WooConfig) -> tuple[dict, dict]:
    """
    Returns (params_dict, kwargs_dict) for requests.
    Uses consumer_key/secret (OAuth query params) if available,
    otherwise falls back to username/app_password (Basic Auth).
    Does NOT mix both methods.
    """
    if cfg.consumer_key and cfg.consumer_secret:
        return (
            {"consumer_key": cfg.consumer_key, "consumer_secret": cfg.consumer_secret},
            {},
        )
    if cfg.username and cfg.app_password:
        return ({}, {"auth": (cfg.username, cfg.app_password)})
    return ({}, {})
```

### Step 5: On the WordPress/WooCommerce side

The user needs to verify (this cannot be automated from Koux Flexible):

1. Go to **WooCommerce → Settings → Advanced → REST API**
2. Find the API key being used in Koux Flexible
3. Ensure the key has **Read** permission checked (not just Write)
4. Or: generate a new key pair with Read+Write and update Koux Flexible
5. If using Application Passwords: ensure the WP user has `administrator` or `shop_manager` role

---

## Files to modify

| File | Change |
|------|--------|
| [`integrations/woocommerce.py`](integrations/woocommerce.py) | Add `test_connection()`, fix `_build_auth()` to avoid mixed-auth |
| [`ventas/import_views.py`](ventas/import_views.py) | Add `woocommerce_test_connection` view, improve error messages |
| [`ventas/urls.py`](ventas/urls.py) | Add route for test connection |
| [`templates/ventas/importaciones_woocommerce.html`](templates/ventas/importaciones_woocommerce.html) | Add "Test Connection" button |
| [`templates/ventas/importaciones_hub.html`](templates/ventas/importaciones_hub.html) | Update warning message to point to Ajustes |

---

## Immediate manual fix (no code changes needed)

The user can fix this right now by:

1. Go to `/produccion/ajustes/` in Koux Flexible
2. Scroll to "Integraciones Externas"
3. Verify the WooCommerce credentials:
   - `Woo Base URL` — should be like `https://www.koux.com.ar`
   - `Woo Consumer Key` — should start with `ck_`
   - `Woo Consumer Secret` — should start with `cs_`
4. Or: leave Consumer Key/Secret empty and use `Woo Username` + `Woo App Password` instead
5. On the WordPress side: verify the API key has **Read** permission
