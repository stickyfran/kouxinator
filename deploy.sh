#!/usr/bin/env bash
# ==============================================================================
# deploy.sh — Sincronizar cambios a flexible.koux.com.ar (Oracle Cloud VM)
# ==============================================================================
# USO:
#   ./deploy.sh
# ==============================================================================

set -euo pipefail

# Configuración del servidor remoto
REMOTE_USER="ubuntu"
REMOTE_HOST="168.75.84.79"
REMOTE_DIR="/home/ubuntu/kouxinator"
SSH_KEY="/home/kes/Descargas/ssh-key-2026-09-06(1).key"

# Directorio local del proyecto (donde reside este script)
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "============================================================"
echo "🚀 Iniciando despliegue a flexible.koux.com.ar"
echo "============================================================"

# 1. Verificar clave SSH
if [ ! -f "$SSH_KEY" ]; then
    echo "❌ Error: No se encontró la clave SSH en $SSH_KEY"
    exit 1
fi

# 2. Sincronizar archivos vía rsync
# IMPORTANTE: Excluimos rigurosamente .env, bases locales, venv y secretos
echo "📦 Sincronizando código fuente..."
rsync -avz --progress \
    --exclude='.env*' \
    --exclude='.git/' \
    --exclude='venv/' \
    --exclude='.venv/' \
    --exclude='node_modules/' \
    --exclude='db.sqlite3' \
    --exclude='*.sqlite3' \
    --exclude='__pycache__/' \
    --exclude='*.pyc' \
    --exclude='.cache/' \
    --exclude='ssl/' \
    --exclude='*.log' \
    --exclude='*.gz' \
    --exclude='*.sql' \
    -e "ssh -i '$SSH_KEY' -o StrictHostKeyChecking=accept-new" \
    "$PROJECT_DIR/" "$REMOTE_USER@$REMOTE_HOST:$REMOTE_DIR/"

echo "✅ Código sincronizado exitosamente."

# 3. Ejecutar tareas de post-deploy en el servidor:
#    - Colectar archivos estáticos (collectstatic)
#    - Ejecutar migraciones pendientes (si las hay)
#    - Asegurar permisos de lectura para Nginx
#    - Reiniciar el servicio Gunicorn de Django
echo "🔄 Ejecutando migraciones, collectstatic y reiniciando servicio..."
ssh -i "$SSH_KEY" -o StrictHostKeyChecking=accept-new "$REMOTE_USER@$REMOTE_HOST" bash << 'EOF'
    set -e
    cd /home/ubuntu/kouxinator
    source venv/bin/activate

    echo "  -> Aplicando migraciones..."
    python manage.py migrate --noinput

    echo "  -> Colectando estáticos..."
    python manage.py collectstatic --noinput

    echo "  -> Asegurando permisos para Nginx..."
    chmod 755 /home/ubuntu
    chmod -R 755 staticfiles/

    echo "  -> Reiniciando servicio Django (Gunicorn)..."
    sudo systemctl restart kouxinator

    echo "  -> Estado del servicio:"
    sudo systemctl status kouxinator --no-pager -n 3
EOF

echo "============================================================"
echo "🎉 ¡Despliegue completado con éxito en flexible.koux.com.ar!"
echo "============================================================"
