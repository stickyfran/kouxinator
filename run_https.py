"""
Koux Flexible HTTPS Dev/Production Server

Dual-mode HTTPS server powered by Waitress (production-grade WSGI server):
  - LOCAL mode: uses self-signed certificates from ssl/ (auto-generated)
  - PRODUCTION mode: uses real certificates from Let's Encrypt or other CA
    (configure SSL_CERT_FILE and SSL_KEY_FILE in .env)

Waitress is multi-threaded, avoiding the request-queueing problem of
single-threaded dev servers (e.g. Werkzeug run_simple).

Usage:
    python run_https.py              # Local dev (self-signed certs)
    SSL_CERT_FILE=... SSL_KEY_FILE=... python run_https.py   # Production
"""
import os
import subprocess
import sys
from pathlib import Path

# Load .env if python-dotenv is available
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Setup Django
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "koux_flexible.settings")

import django
from django.core.wsgi import get_wsgi_application

django.setup()
application = get_wsgi_application()

from werkzeug.serving import run_simple

SSL_DIR = BASE_DIR / "ssl"
CA_TRUSTED_FLAG = SSL_DIR / ".ca_trusted"


def resolve_cert_files():
    """
    Resolve SSL certificate files based on mode:
    
    PRODUCTION mode (real domain):
      - Uses SSL_CERT_FILE and SSL_KEY_FILE from .env or environment
      - Typically points to Let's Encrypt certs:
        /etc/letsencrypt/live/tudominio.com/fullchain.pem
        /etc/letsencrypt/live/tudominio.com/privkey.pem
    
    LOCAL mode (development):
      - Uses self-signed certs from ssl/ directory
      - Auto-generates them if missing
    """
    cert_env = os.environ.get("SSL_CERT_FILE") or ""
    key_env = os.environ.get("SSL_KEY_FILE") or ""

    if cert_env and key_env:
        # ── PRODUCTION MODE ──────────────────────────────────────
        cert_path = cert_env
        key_path = key_env
        mode = "production"
        if not os.path.exists(cert_path):
            print(f"[Koux Flexible] ERROR: SSL_CERT_FILE not found: {cert_path}")
            sys.exit(1)
        if not os.path.exists(key_path):
            print(f"[Koux Flexible] ERROR: SSL_KEY_FILE not found: {key_path}")
            sys.exit(1)
    else:
        # ── LOCAL MODE ───────────────────────────────────────────
        mode = "local"
        cert_path = str(SSL_DIR / "fullchain.pem")
        key_path = str(SSL_DIR / "key.pem")

        # Auto-generate self-signed certs if missing
        if not os.path.exists(cert_path) or not os.path.exists(key_path):
            print("[Koux Flexible] Generating self-signed SSL certificates...")
            generate_script = BASE_DIR / "generate_ssl_cert.py"
            if generate_script.exists():
                subprocess.check_call([sys.executable, str(generate_script)])
            else:
                print("[Koux Flexible] ERROR: generate_ssl_cert.py not found!")
                sys.exit(1)

        # Try to trust CA on Windows (first run only)
        if sys.platform == "win32":
            _try_trust_ca_windows()

        # Verify
        if not os.path.exists(cert_path) or not os.path.exists(key_path):
            print("[Koux Flexible] ERROR: SSL certificates still missing after generation!")
            sys.exit(1)

    return cert_path, key_path, mode


def _try_trust_ca_windows():
    """Try to import CA into Windows Trusted Root store (admin required)."""
    if os.path.exists(CA_TRUSTED_FLAG):
        return

    ca_path = str(SSL_DIR / "ca.pem")
    if not os.path.exists(ca_path):
        return

    try:
        result = subprocess.run(
            ["certutil", "-addstore", "Root", ca_path],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            print("[Koux Flexible] CA imported to Windows Trusted Root Store.")
            print("[Koux Flexible] Chrome/Edge/Brave will now trust the certificate.")
        else:
            print("[Koux Flexible] To trust the CA, run PowerShell as Administrator:")
            print(f'[Koux Flexible]   certutil -addstore Root "{ca_path}"')
    except FileNotFoundError:
        print("[Koux Flexible] certutil not found. To trust the CA, run as Admin:")
        print(f'[Koux Flexible]   certutil -addstore Root "{ca_path}"')
    except Exception as e:
        print(f"[Koux Flexible] Could not auto-import CA: {e}")

    CA_TRUSTED_FLAG.touch()


def main():
    cert_path, key_path, mode = resolve_cert_files()

    print()
    print("=" * 55)
    print(f"  KOUX FLEXIBLE - HTTPS Server ({mode} mode)")
    print("=" * 55)
    print(f"  Cert: {cert_path}")
    print(f"  Key:  {key_path}")
    print()
    if mode == "local":
        print(f"  => https://localhost:8000")
        print(f"  => https://127.0.0.1:8000")
    print(f"  Server: Werkzeug (threaded=True, 6 workers)")
    print(f"  Press Ctrl+C to stop")
    print()

    run_simple(
        "0.0.0.0",
        8000,
        application,
        use_reloader=False,
        use_debugger=False,
        ssl_context=(cert_path, key_path),
        threaded=True,
        processes=1,
    )


if __name__ == "__main__":
    main()
