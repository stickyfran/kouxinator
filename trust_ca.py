"""
Trust the Koux Flexible Dev CA certificate.

Usage:
    python trust_ca.py              # Try to import CA (admin required on Windows)
    python trust_ca.py --firefox    # Show Firefox instructions
"""
import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CA_PEM = BASE_DIR / "ssl" / "ca.pem"


def trust_windows():
    """Import CA into Windows Trusted Root store (requires admin)."""
    if not CA_PEM.exists():
        print(f"[ERROR] CA certificate not found: {CA_PEM}")
        print("  Run 'python generate_ssl_cert.py' first.")
        return False

    print("[Koux Flexible] Importing CA into Windows Trusted Root Store...")
    try:
        result = subprocess.run(
            ["certutil", "-addstore", "Root", str(CA_PEM)],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            print("[OK] CA imported successfully.")
            print("  Chrome, Edge, Brave will now trust the certificate.")
            return True
        else:
            print("[ERROR] Could not import. Run PowerShell as Administrator:")
            print(f'  certutil -addstore Root "{CA_PEM}"')
            return False
    except FileNotFoundError:
        print("[ERROR] certutil not found. Run as Administrator:")
        print(f'  certutil -addstore Root "{CA_PEM}"')
        return False


def show_firefox_instructions():
    """Show instructions for importing CA into Firefox."""
    print()
    print("=" * 55)
    print("  Firefox: Import CA Certificate")
    print("=" * 55)
    print()
    print(f"  CA file: {CA_PEM}")
    print()
    print("  Steps:")
    print("  1. Open Firefox and go to about:preferences#privacy")
    print("  2. Scroll to 'Privacy & Security' -> 'Certificates'")
    print("  3. Click 'View Certificates' -> 'Authorities' tab")
    print("  4. Click 'Import' and select the CA file above")
    print("  5. Check 'Trust this CA to identify websites'")
    print("  6. Click OK")
    print()


def main():
    if not CA_PEM.exists():
        print(f"[ERROR] CA certificate not found: {CA_PEM}")
        print("  Run 'python generate_ssl_cert.py' first.")
        sys.exit(1)

    print("=" * 55)
    print("  Koux Flexible - Trust CA Certificate")
    print("=" * 55)

    if "--firefox" in sys.argv:
        show_firefox_instructions()
        return

    if sys.platform == "win32":
        trust_windows()
        show_firefox_instructions()
    else:
        print("[Info] On Linux/Mac, import manually:")
        print(f"  sudo cp {CA_PEM} /usr/local/share/ca-certificates/koux-flexible-ca.crt")
        print("  sudo update-ca-certificates")
        show_firefox_instructions()


if __name__ == "__main__":
    main()
