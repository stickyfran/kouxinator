#!/usr/bin/env python
import os
import sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kouxinator.settings')
django.setup()

from fiscal.models import ConfiguracionFiscal
from cryptography import x509
from cryptography.hazmat.backends import default_backend

try:
    config = ConfiguracionFiscal.objects.get(pk=1)
    
    if not config.cert_pem:
        print("❌ No hay certificado cargado en la BD")
        sys.exit(1)
    
    print("✓ Certificado cargado en BD\n")
    
    # Parsear certificado
    cert = x509.load_pem_x509_certificate(
        config.cert_pem.encode(), 
        default_backend()
    )
    
    print("Subject completo:", cert.subject.rfc4514_string())
    
    # Extraer CN
    cn_attr = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    if cn_attr:
        cn = cn_attr[0].value
        print(f"CN: {cn}")
        if cn == "20344998877":
            print("⚠️  CN es CUIT - INCORRECTO según manual ARCA (debe ser hostname/nombre servidor)")
        elif cn == "kouxinator":
            print("✓ CN correcto (nombre servidor)")
    else:
        print("❌ No hay CN en el certificado")
    
    # Serial
    print(f"Serial Number: {cert.serial_number}")
    print(f"Válido desde: {cert.not_valid_before}")
    print(f"Válido hasta: {cert.not_valid_after}")
    
except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
