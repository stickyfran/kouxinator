import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kouxinator.settings')
django.setup()

from fiscal.models import ConfiguracionFiscal
config = ConfiguracionFiscal.get()
print('CUIT config:', config.cuit)
print('Homologacion:', config.homologacion)
if config.cert_pem:
    from cryptography.x509 import load_pem_x509_certificate
    cert = load_pem_x509_certificate(config.cert_pem.encode())
    print('Subject:', cert.subject)
    print('Serial:', cert.serial_number)
    print('Valido hasta:', cert.not_valid_after_utc)
else:
    print('Sin certificado cargado')
