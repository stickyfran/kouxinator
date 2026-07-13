"""
fiscal/arca/wsaa.py — Autenticación WSAA (Web Service de Autenticación y Autorización).

Genera un TRA (Ticket de Requerimiento de Acceso), lo firma con el certificado
digital del contribuyente y llama al WSAA de ARCA para obtener Token + Sign.

El token dura 12 horas y se cachea en la tabla TokenWSAA.
"""

import base64
import datetime
import hashlib
import logging
import xml.etree.ElementTree as ET
from io import BytesIO

from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)

# ── URLs WSAA ──
WSAA_URL_HOMO = 'https://wsaahomo.afip.gov.ar/ws/services/LoginCms?WSDL'
WSAA_URL_PROD = 'https://wsaa.afip.gov.ar/ws/services/LoginCms?WSDL'


class TokenWSAA(models.Model):
    """Cache de tokens WSAA. Un registro por servicio."""
    servicio = models.CharField(max_length=30, unique=True)
    token = models.TextField()
    sign = models.TextField()
    expira = models.DateTimeField()

    class Meta:
        app_label = 'fiscal'
        verbose_name = 'Token WSAA'
        verbose_name_plural = 'Tokens WSAA'

    def __str__(self):
        return f'Token {self.servicio} (expira {self.expira})'

    @property
    def esta_vigente(self):
        return timezone.now() < self.expira - datetime.timedelta(minutes=10)


def _generar_tra(servicio: str) -> str:
    """Genera el XML de Ticket de Requerimiento de Acceso."""
    ahora = timezone.now()
    # Ventana: desde 10 min atrás hasta 12 horas adelante
    # ARCA es muy estricto con los tiempos (más de 24h rechaza)
    desde = ahora - datetime.timedelta(minutes=10)
    hasta = ahora + datetime.timedelta(hours=12)

    # Formato ISO 8601 con zona horaria (ARCA lo requiere)
    # Ejemplo: 2026-04-18T14:14:11-03:00
    desde_iso = desde.isoformat()
    hasta_iso = hasta.isoformat()

    tra = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<loginTicketRequest version="1.0">'
        '<header>'
        f'<uniqueId>{int(ahora.timestamp())}</uniqueId>'
        f'<generationTime>{desde_iso}</generationTime>'
        f'<expirationTime>{hasta_iso}</expirationTime>'
        '</header>'
        f'<service>{servicio}</service>'
        '</loginTicketRequest>'
    )
    return tra


def _firmar_tra(tra_xml: str, cert_pem: str, key_pem: str) -> str:
    """
    Firma el TRA con CMS (PKCS#7) usando el certificado y clave privada.
    Retorna el CMS en Base64.
    """
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.serialization import pkcs7
        from cryptography.x509 import load_pem_x509_certificate
    except ImportError:
        raise ImportError(
            'Se requiere la librería "cryptography". '
            'Instalar con: pip install cryptography'
        )

    # Limpiar y normalizar entradas
    cert_pem = cert_pem.strip()
    key_pem = key_pem.strip()

    try:
        cert = load_pem_x509_certificate(cert_pem.encode('utf-8'))
    except Exception as e:
        raise ValueError(
            f'Error al cargar el Certificado (.pem): {e}\n'
            'Asegúrate de que empiece con "-----BEGIN CERTIFICATE-----" y termine con "-----END CERTIFICATE-----" '
            'y que no contenga espacios adicionales ni caracteres extraños.'
        )

    try:
        key = serialization.load_pem_private_key(
            key_pem.encode('utf-8'), password=None,
        )
    except Exception as e:
        raise ValueError(
            f'Error al cargar la Clave Privada (.key): {e}\n'
            'Asegúrate de que empiece con "-----BEGIN PRIVATE KEY-----" (o "-----BEGIN RSA PRIVATE KEY-----") '
            'y termine correspondientemente, sin contraseña/passphrase.'
        )

    # Validar fecha de expiración del certificado
    ahora = datetime.datetime.now(datetime.timezone.utc)
    if cert.not_valid_after_utc < ahora:
        expira_local = cert.not_valid_after_utc.astimezone()
        raise ValueError(
            f'El certificado de ARCA ha expirado el: {expira_local.strftime("%Y-%m-%d %H:%M:%S %Z")}.\n'
            'Debes generar un nuevo certificado en la web de ARCA/AFIP.'
        )

    # Validar que el certificado coincida con la clave privada
    try:
        cert_pub_numbers = cert.public_key().public_numbers()
        key_pub_numbers = key.public_key().public_numbers()
        if cert_pub_numbers != key_pub_numbers:
            raise ValueError(
                'El certificado (.pem) no coincide con la clave privada (.key) provista.\n'
                'Asegúrate de que estás usando la clave privada con la cual generaste el CSR para este certificado.'
            )
    except Exception as e:
        if not isinstance(e, ValueError):
            raise ValueError(f'Error al validar consistencia entre certificado y clave privada: {e}')
        raise

    # PKCS7 sign (DER, detached=False → opaque signed data)
    try:
        signed = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(tra_xml.encode('utf-8'))
            .add_signer(cert, key, hashes.SHA256())
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary])
        )
    except Exception as e:
        raise ValueError(f'Error al firmar el Ticket de Requerimiento de Acceso (TRA): {e}')

    return base64.b64encode(signed).decode('ascii')


def _login_cms(cms_base64: str, homologacion: bool = True) -> dict:
    """
    Llama al WS LoginCms de ARCA y retorna {token, sign, expira}.
    """
    try:
        from zeep import Client
        from zeep.transports import Transport
        from requests import Session
    except ImportError:
        raise ImportError(
            'Se requieren "zeep" y "requests". '
            'Instalar con: pip install zeep requests'
        )

    url = WSAA_URL_HOMO if homologacion else WSAA_URL_PROD
    
    import ssl
    from requests.adapters import HTTPAdapter
    class AFIPAdapter(HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):
            context = ssl.create_default_context()
            context.set_ciphers('DEFAULT@SECLEVEL=1')
            kwargs['ssl_context'] = context
            return super().init_poolmanager(*args, **kwargs)

    session = Session()
    session.verify = True
    session.mount('https://', AFIPAdapter())

    client = Client(url, transport=Transport(session=session))
    response = client.service.loginCms(cms_base64)

    # Parsear XML de respuesta
    root = ET.fromstring(response)
    header = root.find('.//header')

    if header is None:
        raise ValueError(
            'ARCA no devolvió un header válido. '
            'Posible causa: El alias NO está autorizado para el servicio solicitado.\n\n'
            'Solución:\n'
            '1. Ir a https://www.arca.gob.ar\n'
            '2. Servicio: "Administrador de Relaciones de Clave Fiscal"\n'
            '3. "Nueva Relación" → Servicio: "WSFe - Facturación Electrónica"\n'
            '4. Confirmar y logout/login'
        )

    token = None
    sign = None
    credentials = root.find('.//credentials')
    if credentials is not None:
        token = credentials.findtext('token')
        sign = credentials.findtext('sign')
    
    expira_str = header.findtext('expirationTime')

    if not token or not sign or not expira_str:
        raise ValueError(
            f'ARCA devolvió campos vacíos: token={token}, sign={sign}, expira={expira_str}\n'
            'Causa probable: El computador fiscal NO está autorizado para este servicio en ARCA.\n'
            'Debes autorizar el alias en "Administrador de Relaciones de Clave Fiscal" → "Nueva Relación"'
        )

    # Parsear fecha ISO
    expira = datetime.datetime.fromisoformat(expira_str.replace('Z', '+00:00'))
    if timezone.is_naive(expira):
        expira = timezone.make_aware(expira)

    return {
        'token': token,
        'sign': sign,
        'expira': expira,
    }


def obtener_autorizacion(servicio: str = 'wsfe') -> dict:
    """
    Obtiene Token + Sign para el servicio indicado.
    Usa cache (TokenWSAA) si el token sigue vigente; de lo contrario renueva.

    Retorna dict {'token': str, 'sign': str}.
    """
    from fiscal.models import ConfiguracionFiscal

    # Intentar usar token cacheado
    try:
        cached = TokenWSAA.objects.get(servicio=servicio)
        if cached.esta_vigente:
            logger.debug(f'WSAA: usando token cacheado para {servicio} (expira {cached.expira})')
            return {'token': cached.token, 'sign': cached.sign}
    except TokenWSAA.DoesNotExist:
        cached = None

    # Renovar token
    config = ConfiguracionFiscal.get()
    if not config.cert_pem or not config.key_pem:
        raise ValueError(
            'No se configuró certificado/clave PEM en Configuración Fiscal. '
            'Ir a Ajustes → Gestión Fiscal → Datos del Contribuyente.'
        )

    logger.info(f'WSAA: renovando token para servicio {servicio}...')

    tra_xml = _generar_tra(servicio)
    cms = _firmar_tra(tra_xml, config.cert_pem, config.key_pem)
    
    try:
        resultado = _login_cms(cms, homologacion=config.homologacion)
    except ValueError as e:
        logger.error(f'WSAA: Error de autorización: {e}')
        raise

    # Guardar en cache
    try:
        TokenWSAA.objects.update_or_create(
            servicio=servicio,
            defaults={
                'token': resultado['token'],
                'sign': resultado['sign'],
                'expira': resultado['expira'],
            },
        )
    except Exception as e:
        logger.error(f'WSAA: Error al guardar token: {e}')
        raise

    logger.info(f'WSAA: token renovado para {servicio}, expira {resultado["expira"]}')
    return {'token': resultado['token'], 'sign': resultado['sign']}
