# Certificado ARCA/AFIP para Kouxinator

## 📋 Información del Certificado

- **CUIT**: 20344998877
- **Organización**: Kouxinator  
- **País**: AR (Argentina)
- **Válido desde**: 18 de abril de 2026
- **Válido hasta**: 18 de abril de 2027
- **Tipo**: Autofirmado (para testing/homologación)

## 📂 Archivos Generados

1. **ARCA_PARA_AFIP.csr** — Solicitud de firma (Certificate Signing Request) PKCS#10
2. **ARCA_CLAVE_PRIVADA.key** — Clave privada RSA 2048 bits (corresponde al CSR)
3. **ARCA_CERTIFICADO.pem** — Certificado autofirmado (para referencia solamente)

## 🔧 Pasos para Configurar

### 1. Registrar CSR en ARCA (Homologación) ⭐ IMPORTANTE

Este es el primer paso obligatorio:

1. **Accede a**: https://homo.afip.gob.ar/wsass/
2. **Inicia sesión** con tu usuario AFIP
3. **Busca**: El servicio **WSFE** (WebServiceFacturaElectrónica)
4. **Selecciona**: "Solicitar nuevo certificado"
5. **Sube el archivo**: `ARCA_PARA_AFIP.csr`
6. **Verifica** que el CUIT sea **20344998877**
7. **Espera confirmación** (puede tomar minutos u horas)
8. **Descarga** el certificado firmado que AFIP te dará (será un archivo `.crt` o `.pem`)

### 2. Cargar Certificado Firmado en Kouxinator

Una vez que AFIP te devuelva el certificado firmado:

- Abre https://localhost:8000/fiscal/configuracion/
- En **"Certificado .pem"**: Pega el contenido del certificado que AFIP te envió
- En **"Clave privada .key"**: Copia el contenido de `ARCA_CLAVE_PRIVADA.key`
- Verifica que **CUIT** sea: `20344998877`
- Asegúrate que **"Modo homologación"** esté **activado** ✅
- **Guarda** la configuración

### 3. Probar Conexión

- Abre https://localhost:8000/fiscal/configuracion/
- Haz clic en el botón **"Probar Conexión"**
- Debería indicar éxito ✓

## ⚠️ Notas Importantes

- El **CSR es la solicitud sin firmar** — AFIP es quien debe firmarlo con su propia CA
- El certificado autofirmado (`ARCA_CERTIFICADO.pem`) es solo para referencia
- Solo el certificado **firmado por AFIP** funcionará con los servidores de ARCA
- Esto es para **HOMOLOGACIÓN** (testing)

## 🔐 Seguridad

- Estas claves son **solo para testing**
- No las compartas innecesariamente
- En producción, usa certificados válidos de una CA registrada

## 🔐 Para Producción

Cuando estés listo para producción:

1. Repetir los pasos 1-3 pero usando:
   - https://afip.gob.ar/ws/WSASS/ (en lugar de homo.afip.gob.ar)
   - Desactivar **"Modo homologación"** en la configuración

---

**Generado**: 18 de abril de 2026
