#!/bin/bash
# Koux Flexible - Trust CA Certificate
set -e

cd "$(dirname "$0")"

echo "========================================"
echo "  KOUX FLEXIBLE - Trust CA Certificate"
echo "========================================"
echo ""

# Activar venv
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo "ERROR: venv not found. Run: python -m venv venv && pip install -r requirements.txt"
    exit 1
fi

echo "Importing CA certificate..."
echo "Note: On Linux, this may need sudo to copy to /usr/local/share/ca-certificates/"
echo ""

python trust_ca.py "$@"

echo ""
echo "Done."
