from cryptography import x509
from cryptography.hazmat.primitives import serialization, hashes

with open('ARCA_CLAVE_PRIVADA.key', 'rb') as f:
    key = serialization.load_pem_private_key(f.read(), password=None)

csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([
    x509.NameAttribute(x509.NameOID.COUNTRY_NAME, 'AR'),
    x509.NameAttribute(x509.NameOID.ORGANIZATION_NAME, 'KouxFlexible'),
    x509.NameAttribute(x509.NameOID.COMMON_NAME, 'kouxinator'),
    x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, 'CUIT 20344998877'),
])).sign(key, hashes.SHA256())

with open('ARCA_PARA_AFIP.csr', 'wb') as f:
    f.write(csr.public_bytes(serialization.Encoding.PEM))

print('CSR generado OK')
print('Subject:', csr.subject.rfc4514_string())
