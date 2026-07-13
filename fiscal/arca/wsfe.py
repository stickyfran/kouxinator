"""
fiscal/arca/wsfe.py — Facturación Electrónica WSFE (Web Service de Factura Electrónica).

Implementa las llamadas al WSFE de ARCA:
- FECompUltimoAutorizado: obtener último nro de comprobante
- FECAESolicitar: solicitar CAE para un comprobante
- FECompConsultar: consultar un comprobante emitido
"""

import datetime
import logging
from decimal import Decimal

from django.utils import timezone

from fiscal.arca.wsaa import obtener_autorizacion

logger = logging.getLogger(__name__)

# ── URLs WSFE ──
WSFE_URL_HOMO = 'https://wswhomo.afip.gov.ar/wsfev1/service.asmx?WSDL'
WSFE_URL_PROD = 'https://servicios1.afip.gov.ar/wsfev1/service.asmx?WSDL'

# ── Mapeo de alícuotas IVA para WSFE ──
ALICUOTAS_IVA = {
    3: Decimal('0'),       # 0%
    4: Decimal('10.50'),   # 10.5%
    5: Decimal('21.00'),   # 21%
    6: Decimal('27.00'),   # 27%
    8: Decimal('5.00'),    # 5%
    9: Decimal('2.50'),    # 2.5%
}


def _get_client(homologacion: bool = True):
    """Obtiene un cliente SOAP configurado para WSFE."""
    try:
        from zeep import Client
        from zeep.transports import Transport
        from requests import Session
    except ImportError:
        raise ImportError(
            'Se requieren "zeep" y "requests". '
            'Instalar con: pip install zeep requests'
        )

    url = WSFE_URL_HOMO if homologacion else WSFE_URL_PROD
    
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
    
    return Client(url, transport=Transport(session=session))


def _auth_dict(homologacion: bool = True) -> dict:
    """Genera el dict Auth con Token, Sign y CUIT para las llamadas WSFE."""
    from fiscal.models import ConfiguracionFiscal
    config = ConfiguracionFiscal.get()
    if not config.cuit:
        raise ValueError(
            'Falta configurar el CUIT en la Configuración Fiscal. '
            'Por favor, ve a Ajustes → Gestión Fiscal.'
        )
    auth = obtener_autorizacion('wsfe')
    return {
        'Token': auth['token'],
        'Sign': auth['sign'],
        'Cuit': int(config.cuit),
    }


def ultimo_comprobante(tipo_cbte: int, punto_venta: int, homologacion: bool = True) -> int:
    """
    FECompUltimoAutorizado: obtiene el último nro de comprobante autorizado.

    Args:
        tipo_cbte: Tipo de comprobante (1=Fac A, 6=Fac B, 11=Fac C, etc.)
        punto_venta: Punto de venta
        homologacion: True para testing, False para producción

    Returns:
        Último número de comprobante autorizado (int)
    """
    client = _get_client(homologacion)
    auth = _auth_dict(homologacion)

    response = client.service.FECompUltimoAutorizado(
        Auth=auth,
        PtoVta=punto_venta,
        CbteTipo=tipo_cbte,
    )

    if response.Errors:
        errores = '; '.join(
            f'[{e.Code}] {e.Msg}' for e in response.Errors.Err
        )
        sugerencia = ""
        for e in response.Errors.Err:
            if e.Code in (501, 502):
                sugerencia = "\nSugerencia: Verifica que el Punto de Venta esté habilitado en AFIP para Factura Electrónica (Web Services) y coincida con el configurado en Ajustes -> Gestión Fiscal."
            elif e.Code == 600:
                sugerencia = "\nSugerencia: El Token o Firma de WSAA expiró o es inválido. Intenta borrar el token cacheado en la base de datos."
        raise Exception(f'Error WSFE FECompUltimoAutorizado: {errores}{sugerencia}')

    nro = response.CbteNro
    logger.info(f'WSFE: último comprobante tipo={tipo_cbte} pv={punto_venta}: #{nro}')
    return nro


def solicitar_cae(comprobante_data: dict, homologacion: bool = True) -> dict:
    """
    FECAESolicitar: solicita CAE para un comprobante.

    Args:
        comprobante_data: dict con los datos del comprobante:
            - tipo_cbte (int): código ARCA del tipo
            - punto_venta (int)
            - concepto (int): 1=Productos, 2=Servicios, 3=Ambos
            - tipo_doc (int): 80=CUIT, 96=DNI, 99=CF
            - nro_doc (int/str): número de documento
            - desde (int): nro comprobante desde
            - hasta (int): nro comprobante hasta (= desde para 1 cbte)
            - fecha_cbte (str): YYYYMMDD
            - neto_gravado (Decimal)
            - neto_no_gravado (Decimal)
            - exento (Decimal)
            - total (Decimal)
            - iva_items (list[dict]): lista de {id_iva, base_imp, importe}
            - tributos (list[dict], optional): percepciones IIBB, etc.
            - fecha_vto_pago (str, optional): YYYYMMDD
            - fecha_serv_desde (str, optional): YYYYMMDD (solo concepto 2 o 3)
            - fecha_serv_hasta (str, optional): YYYYMMDD (solo concepto 2 o 3)
        homologacion: True para testing

    Returns:
        dict con: cae, cae_vto, resultado, observaciones, response_raw
    """
    client = _get_client(homologacion)
    auth = _auth_dict(homologacion)

    # Armar array de alícuotas IVA
    iva_array = []
    for item in comprobante_data.get('iva_items', []):
        iva_array.append({
            'Id': item['id_iva'],
            'BaseImp': float(item['base_imp']),
            'Importe': float(item['importe']),
        })

    # Armar array de tributos (percepciones IIBB, etc.)
    tributos_array = []
    for t in comprobante_data.get('tributos', []):
        tributos_array.append({
            'Id': t['id_tributo'],
            'Desc': t.get('desc', ''),
            'BaseImp': float(t.get('base_imp', 0)),
            'Alic': float(t.get('alic', 0)),
            'Importe': float(t['importe']),
        })

    # Detalle del comprobante
    detalle = {
        'Concepto': comprobante_data.get('concepto', 1),
        'DocTipo': comprobante_data['tipo_doc'],
        'DocNro': int(comprobante_data['nro_doc']),
        'CbteDesde': comprobante_data['desde'],
        'CbteHasta': comprobante_data['hasta'],
        'CbteFch': comprobante_data['fecha_cbte'],
        'ImpTotal': float(comprobante_data['total']),
        'ImpTotConc': float(comprobante_data.get('neto_no_gravado', 0)),
        'ImpNeto': float(comprobante_data.get('neto_gravado', 0)),
        'ImpOpEx': float(comprobante_data.get('exento', 0)),
        'ImpIVA': float(sum(i['importe'] for i in comprobante_data.get('iva_items', []))),
        'ImpTrib': float(sum(t['importe'] for t in comprobante_data.get('tributos', []))),
        'MonId': 'PES',
        'MonCotiz': 1,
    }

    # Agregar IVA si hay items
    if iva_array:
        detalle['Iva'] = {'AlicIva': iva_array}

    # Agregar tributos si hay
    if tributos_array:
        detalle['Tributos'] = {'Tributo': tributos_array}

    # Fechas de servicio (solo para concepto 2 o 3)
    concepto = comprobante_data.get('concepto', 1)
    if concepto in (2, 3):
        detalle['FchServDesde'] = comprobante_data.get('fecha_serv_desde', '')
        detalle['FchServHasta'] = comprobante_data.get('fecha_serv_hasta', '')
        detalle['FchVtoPago'] = comprobante_data.get('fecha_vto_pago', '')

    # Request
    fe_cab = {
        'CantReg': 1,
        'PtoVta': comprobante_data['punto_venta'],
        'CbteTipo': comprobante_data['tipo_cbte'],
    }

    logger.info(
        f'WSFE: solicitando CAE para tipo={comprobante_data["tipo_cbte"]} '
        f'pv={comprobante_data["punto_venta"]} nro={comprobante_data["desde"]}'
    )

    response = client.service.FECAESolicitar(
        Auth=auth,
        FeCAEReq={
            'FeCabReq': fe_cab,
            'FeDetReq': {'FECAEDetRequest': [detalle]},
        },
    )

    # Parsear respuesta
    resultado = _parsear_respuesta_cae(response)

    logger.info(
        f'WSFE: resultado={resultado["resultado"]} '
        f'CAE={resultado.get("cae", "N/A")} '
        f'obs={resultado.get("observaciones", "")}'
    )

    return resultado


def _parsear_respuesta_cae(response) -> dict:
    """Parsea la respuesta de FECAESolicitar."""
    result = {
        'resultado': 'R',
        'cae': '',
        'cae_vto': None,
        'observaciones': '',
        'response_raw': None,
    }

    # Serializar respuesta cruda a dict para almacenamiento
    try:
        from zeep.helpers import serialize_object
        result['response_raw'] = serialize_object(response)
    except Exception:
        pass

    # Errores globales
    if response.Errors:
        errores = '; '.join(
            f'[{e.Code}] {e.Msg}' for e in response.Errors.Err
        )
        sugerencia = ""
        for e in response.Errors.Err:
            if e.Code in (501, 502):
                sugerencia = "\nSugerencia: El Punto de Venta no está habilitado para factura electrónica o no coincide con tu configuración."
            elif e.Code == 600:
                sugerencia = "\nSugerencia: Autenticación rechazada. El token/firma no es válido."
        result['observaciones'] = f"{errores}{sugerencia}"
        return result

    # Detalle del primer (y único) comprobante
    det = response.FeDetResp.FECAEDetResponse[0]
    result['resultado'] = det.Resultado  # 'A' o 'R'

    if det.Resultado == 'A':
        result['cae'] = det.CAE or ''
        if det.CAEFchVto:
            try:
                result['cae_vto'] = datetime.datetime.strptime(
                    det.CAEFchVto, '%Y%m%d'
                ).date()
            except (ValueError, TypeError):
                pass

    # Observaciones (pueden existir incluso con Resultado='A')
    obs_list = []
    if det.Observaciones:
        for o in det.Observaciones.Obs:
            obs_list.append(f'[{o.Code}] {o.Msg}')
    result['observaciones'] = '; '.join(obs_list)

    return result


def consultar_comprobante(
    tipo_cbte: int, punto_venta: int, numero: int, homologacion: bool = True
) -> dict:
    """
    FECompConsultar: consulta un comprobante ya emitido.

    Returns:
        dict con datos del comprobante según respuesta ARCA.
    """
    client = _get_client(homologacion)
    auth = _auth_dict(homologacion)

    response = client.service.FECompConsultar(
        Auth=auth,
        FeCompConsReq={
            'CbteTipo': tipo_cbte,
            'CbteNro': numero,
            'PtoVta': punto_venta,
        },
    )

    if response.Errors:
        errores = '; '.join(
            f'[{e.Code}] {e.Msg}' for e in response.Errors.Err
        )
        sugerencia = ""
        for e in response.Errors.Err:
            if e.Code in (501, 502):
                sugerencia = "\nSugerencia: Revisa el punto de venta o tipo de comprobante en tu configuración."
        raise Exception(f'Error WSFE FECompConsultar: {errores}{sugerencia}')

    result_cbte = response.ResultGet
    try:
        from zeep.helpers import serialize_object
        return serialize_object(result_cbte)
    except Exception:
        return {'raw': str(result_cbte)}
