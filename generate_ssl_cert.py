#!/usr/bin/env python
"""
Genera una cadena de certificados SSL para desarrollo local con Koux Flexible.

Crea en ssl/:
  ca.pem        - Certificado root CA (importar en el navegador para confiar)
  ca-key.pem    - Clave privada de la CA
  cert.pem      - Certificado del servidor (firmado por la CA)
  key.pem       - Clave privada del servidor
  fullchain.pem - cert.pem + ca.pem concatenados (para runserver_plus)

Los certificados incluyen SANs para localhost, 127.0.0.1 y la IP LAN detectada.
Validez CA: 10 anios. Validez servidor: 2 anios.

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
    from cryptography.x509.oid import (
        AuthorityInformationAccessOID,
        ExtendedKeyUsageOID,
        NameOID,
    )
except ImportError:
    print("ERROR: El paquete 'cryptography' no esta instalado.")
    print("       Ejecuta: pip install -r requirements.txt")
    sys.exit(1)

BASE_DIR = Path(__file__).resolve().parent
SSL_DIR = BASE_DIR / "ssl"
SSL_DIR.mkdir(exist_ok=True)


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


def gen_key():
    return rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend(),
    )


def save_key(path: Path, key):
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def main():
    print("=" * 55)
    print("  Generando cadena de certificados SSL (CA + servidor)")
    print("=" * 55)

    lan_ip = get_lan_ip()
    now = datetime.datetime.now(datetime.timezone.utc)

    # ── 1. CA root ─────────────────────────────────────────────
    print("\n[1/2] Generando CA root...")
    ca_key = gen_key()
    ca_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Koux Flexible Dev CA"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Koux Flexible Dev"),
        x509.NameAttribute(NameOID.COUNTRY_NAME, "AR"),
    ])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256(), default_backend())
    )
    save_key(SSL_DIR / "ca-key.pem", ca_key)
    (SSL_DIR / "ca.pem").write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    # ── 2. Certificado del servidor ────────────────────────────
    print("[2/2] Generando certificado del servidor...")
    srv_key = gen_key()

    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
    ]
    if lan_ip and lan_ip != "127.0.0.1":
        san_entries.append(x509.IPAddress(ipaddress.IPv4Address(lan_ip)))

    srv_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Koux Flexible Dev"),
        x509.NameAttribute(NameOID.COUNTRY_NAME, "AR"),
    ])
    srv_cert = (
        x509.CertificateBuilder()
        .subject_name(srv_name)
        .issuer_name(ca_name)
        .public_key(srv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=730))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        # CRL + OCSP endpoints pointing to localhost (fail instantly instead of
        # Windows/Chrome trying to discover remote endpoints and timing out ~14s).
        .add_extension(
            x509.CRLDistributionPoints([
                x509.DistributionPoint(
                    full_name=[x509.UniformResourceIdentifier("http://localhost/crl")],
                    relative_name=None,
                    crl_issuer=None,
                    reasons=None,
                )
            ]),
            critical=False,
        )
        .add_extension(
            x509.AuthorityInformationAccess([
                x509.AccessDescription(
                    AuthorityInformationAccessOID.OCSP,
                    x509.UniformResourceIdentifier("http://localhost/ocsp")
                ),
                x509.AccessDescription(
                    AuthorityInformationAccessOID.CA_ISSUERS,
                    x509.UniformResourceIdentifier("http://localhost/ca")
                ),
            ]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256(), default_backend())
    )
    save_key(SSL_DIR / "key.pem", srv_key)
    srv_cert_pem = srv_cert.public_bytes(serialization.Encoding.PEM)
    ca_cert_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    (SSL_DIR / "cert.pem").write_bytes(srv_cert_pem)
    # fullchain: servidor + CA (necesario para que Werkzeug envie la cadena completa)
    (SSL_DIR / "fullchain.pem").write_bytes(srv_cert_pem + ca_cert_pem)

    # ── Resumen ────────────────────────────────────────────────
    print(f"\nArchivos generados en: {SSL_DIR}")
    print(f"  ca.pem        - CA root (importar en el navegador)")
    print(f"  ca-key.pem    - Clave privada CA (no compartir)")
    print(f"  cert.pem      - Certificado servidor")
    print(f"  key.pem       - Clave privada servidor")
    print(f"  fullchain.pem - Cadena completa (usada por el servidor)")
    print(f"\nSANs del certificado servidor:")
    print(f"  - localhost")
    print(f"  - 127.0.0.1")
    if lan_ip and lan_ip != "127.0.0.1":
        print(f"  - {lan_ip}  (IP LAN detectada)")

    print("\nPara confiar en el certificado (importar ssl/ca.pem):")
    print("  Windows: Doble clic en ssl\\ca.pem -> Instalar certificado")
    print("           -> Almacen: 'Entidades de Certificacion de Raiz de Confianza'")
    print("  Firefox: Configuracion -> Privacidad -> Ver certificados -> Importar ca.pem")
    print("           (marcar 'Confiar para identificar sitios web')")
    print("  Linux/Chrome: certutil -d sql:$HOME/.pki/nssdb -A -t 'CT,,' \\")
    print("                  -n 'Koux Flexible Dev CA' -i ssl/ca.pem")
    print("\nListo.")


if __name__ == "__main__":
    main()
