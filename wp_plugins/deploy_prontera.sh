#!/usr/bin/env bash
# ==============================================================================
# Script de Despliegue Rápido de Prontera Plugin (prontera.com.ar)
# Uso: ./deploy_prontera.sh
# ==============================================================================
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
cd "$DIR"

if command -v python3 >/dev/null 2>&1; then
    python3 "$DIR/deploy_prontera.py" "$@"
else
    echo "❌ Error: Python 3 no está instalado o no se encuentra en el PATH."
    exit 1
fi
