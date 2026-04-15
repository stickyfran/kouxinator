#!/bin/bash
# Kouxinator - Servidor de desarrollo con HTTPS
set -e

cd "$(dirname "$0")"

# Activar venv (bash/zsh)
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo "ERROR: venv no encontrado. Ejecuta: python -m venv venv && pip install -r requirements.txt"
    exit 1
fi

# Aplicar migraciones pendientes
echo "Verificando migraciones..."
python manage.py migrate --run-syncdb 2>/dev/null || true

# Generar certificado SSL si no existe
if [ ! -f "ssl/fullchain.pem" ]; then
    echo "Generando certificado SSL autofirmado..."
    python generate_ssl_cert.py
fi

echo ""
echo "========================================"
echo "  Servidor corriendo en: https://127.0.0.1:8000"
echo "  Presiona Ctrl+C para detener"
echo "========================================"
echo ""

python manage.py runserver_plus --cert-file ssl/fullchain.pem --key-file ssl/key.pem --nopin --reloader-type watchdog
