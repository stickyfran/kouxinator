#!/usr/bin/env python
"""
Genera un certificado SSL autofirmado para desarrollo local con Kouxinator.

Crea ssl/cert.pem y ssl/key.pem en la raiz del proyecto.
El certificado incluye SANs para localhost, 127.0.0.1 y la IP LAN detectada.
Validez: 10 anios.

Uso:
    python generate_ssl_cert.py
"""
import datetime
import ipaddress
import socket
import sys
from pathlib import Path

try:
    from cryptography import x509
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except ImportError:
    print("ERROR: El paquete 'cryptography' no esta instalado.")
    print("       Ejecuta: pip install -r requirements.txt")
    sys.exit(1)

BASE_DIR = Path(__file__).resolve().parent
SSL_DIR = BASE_DIR / "ssl"
SSL_DIR.mkdir(exist_ok=True)

CERT_FILE = SSL_DIR / "cert.pem"
KEY_FILE = SSL_DIR / "key.pem"


def get_lan_ip():
    """Detecta la IP de red local (LAN) de la maquina."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None


def main():
    print("=" * 50)
    print("  Generando certificado SSL autofirmado...")
    print("=" * 50)

    # Detectar IP LAN
    lan_ip = get_lan_ip()

    # Generar clave RSA 2048 bits
    print("\nGenerando clave RSA 2048 bits...")
    key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend(),
    )

    # Nombre del certificado
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "kouxinator.local"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Kouxinator Dev"),
        x509.NameAttribute(NameOID.COUNTRY_NAME, "AR"),
    ])

    # Subject Alternative Names (necesario para Chrome/Firefox modernos)
    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
    ]
    if lan_ip and lan_ip != "127.0.0.1":
        san_entries.append(x509.IPAddress(ipaddress.IPv4Address(lan_ip)))

    now = datetime.datetime.now(datetime.timezone.utc)

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(
            x509.SubjectAlternativeName(san_entries),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .sign(key, hashes.SHA256(), default_backend())
    )

    # Guardar clave privada (sin contrasenia)
    KEY_FILE.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )

    # Guardar certificado
    CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    print(f"\nArchivos generados en: {SSL_DIR}")
    print(f"  Certificado: cert.pem")
    print(f"  Clave:       key.pem")
    print(f"  Validez:     10 anios")
    print(f"\nSANs incluidos en el certificado:")
    print(f"  - localhost")
    print(f"  - 127.0.0.1")
    if lan_ip and lan_ip != "127.0.0.1":
        print(f"  - {lan_ip}  (IP LAN detectada)")
    else:
        print(f"  (IP LAN no detectada)")

    print("\nPara confiar en el certificado sin advertencias del navegador:")
    print("  Windows: Doble clic en ssl\\cert.pem -> Instalar certificado")
    print("           -> Almacen: 'Entidades de Certificacion de Raiz de Confianza'")
    print("  Firefox: Configuracion -> Privacidad -> Ver certificados -> Importar")
    print("\nListo.")


if __name__ == "__main__":
    main()
