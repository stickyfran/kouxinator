# Guía de Primer Inicio y Configuración de Certificados ARCA / AFIP

Esta guía detalla el proceso completo para configurar la facturación electrónica en **Koux Flexible** utilizando los servicios de **ARCA** (ex-AFIP), desde la generación de claves en tu computadora hasta la prueba de conexión y habilitación de servicios.

---

## Requisitos Previos

1. Tener instalada la herramienta **OpenSSL**. En Windows, se instala automáticamente con Git (usualmente disponible en Git Bash) o puedes descargar un binario oficial.
2. Tener Clave Fiscal de AFIP con nivel de seguridad 3 o superior.
3. CUIT del contribuyente a configurar.

---

## Paso 1: Generar la Clave Privada y el CSR (Certificate Signing Request)

El CSR es un archivo de solicitud de firma que enviarás a la web de ARCA para obtener tu certificado de firma digital.

Abre una terminal (PowerShell, CMD o Git Bash) y ejecuta los siguientes comandos:

1. **Generar la clave privada (.key):**
   ```bash
   openssl genrsa -out koux_flexible.key 2048
   ```
   > [!WARNING]
   > Guarda este archivo `koux_flexible.key` de forma segura. Nunca lo compartas públicamente ni lo subas a repositorios.

2. **Generar la solicitud de firma (.csr):**
   Reemplaza `TU_RAZON_SOCIAL` y tu `CUIT` real.
   ```bash
   openssl req -new -key koux_flexible.key -out koux_flexible.csr -subj "/CN=koux_flexible/O=TU_RAZON_SOCIAL/serialNumber=CUIT_SIN_GUIONES/C=AR"
   ```
   *Ejemplo:* `-subj "/CN=koux_flexible/O=Mi Empresa SRL/serialNumber=20304050607/C=AR"`

Este comando creará el archivo `koux_flexible.csr` en la carpeta donde ejecutaste la terminal.

---

## Paso 2: Subir el CSR a ARCA y Descargar el Certificado (.crt / .pem)

1. Ingresa al portal de AFIP/ARCA ([https://auth.afip.gob.ar](https://auth.afip.gob.ar)) con tu CUIT y Clave Fiscal.
2. Busca el servicio **"Administración de Certificados Digitales"**.
   - *Nota: Si no tienes el servicio habilitado, agrégalo desde el "Administrador de Relaciones de Clave Fiscal".*
3. Selecciona el **Alias** (si ya lo creaste) o crea uno nuevo:
   - Presiona **"Crear Alias"**.
   - Ingresa un nombre identificatorio (ej. `koux_flexible`).
   - Sube el archivo `koux_flexible.csr` generado en el Paso 1.
4. Una vez subido, el sistema de ARCA procesará la solicitud y te permitirá **Descargar** el certificado digital firmado. El archivo descargado suele tener la extensión `.crt` (ej. `koux_flexible.crt`).
5. Abre el archivo `.crt` descargado con cualquier editor de texto plano (como Bloc de Notas o VS Code). Su contenido se verá similar a:
   ```text
   -----BEGIN CERTIFICATE-----
   MIIFdzCCA1+gAwIBAgIIbFh/tTz9ZgEwDQYJKoZIhvcNAQELBQAwTDELMAkGA1UE
   ...
   -----END CERTIFICATE-----
   ```

---

## Paso 3: Asociar el Computador Fiscal al Servicio WSFE (Facturación Electrónica)

> [!IMPORTANT]
> Este paso es fundamental. Si no asocias el certificado al servicio de facturación, ARCA rechazará la conexión con el error *"El alias no está autorizado para este servicio"*.

1. En la web de AFIP/ARCA, dirígete al servicio **"Administrador de Relaciones de Clave Fiscal"**.
2. Haz clic en **"Nueva Relación"** y luego en **"Buscar"**.
3. Selecciona la categoría **"ARCA"** (o **"AFIP"**) → **"Servicios Interactivos"**.
4. Busca y selecciona **"Facturación Electrónica - WSFE"** (o similar para Homologación: **"WSFE - Facturación Electrónica (Homologación)"** si estás probando).
5. En el campo **"Representante"**, haz clic en **"Buscar"** y selecciona el **Alias** que creaste en el Paso 2.
6. Haz clic en **"Confirmar"**. 
7. *Recomendado:* Cierra la sesión de AFIP y vuelve a iniciarla para que se actualicen las credenciales en sus servidores.

---

## Paso 4: Configurar los Certificados en Koux Flexible

1. Inicia sesión en el panel de administración de **Koux Flexible**.
2. Dirígete a **Ajustes → Gestión Fiscal → Configuración** (o ingresa directamente a la URL `/fiscal/configuracion/`).
3. Completa los datos requeridos:
   - **CUIT:** 11 dígitos, sin guiones (ej: `20304050607`).
   - **Punto de Venta:** El número de punto de venta habilitado en AFIP para Factura Electrónica vía Web Service (generalmente diferente al de facturación manual).
   - **Modo Homologación:** Activa esta opción si estás utilizando certificados de prueba (entorno de pruebas de AFIP) o desactivada si ya estás en producción.
4. En los campos de texto de **Certificados**:
   - **Certificado ARCA (.pem):** Copia y pega el contenido completo del archivo `.crt` obtenido en el **Paso 2**. Debe incluir los delimitadores `-----BEGIN CERTIFICATE-----` y `-----END CERTIFICATE-----`.
   - **Clave Privada (.key):** Copia y pega el contenido completo del archivo `koux_flexible.key` generado en el **Paso 1**. Debe incluir los delimitadores `-----BEGIN PRIVATE KEY-----` (o `-----BEGIN RSA PRIVATE KEY-----`) y su correspondiente línea final.
5. Haz clic en **Guardar Cambios**.
6. Presiona el botón **"Probar Conexión ARCA"**.
   - El sistema validará que los formatos de PEM sean correctos, verificará que el certificado no esté expirado, y comprobará matemáticamente que la clave privada provista sea la que firmó dicho certificado.
   - Si todo es correcto, verás un mensaje de éxito indicando que el token WSAA se ha guardado correctamente.

---

## Resolviendo Problemas Comunes (FAQ)

### 1. El sistema dice "Error al cargar la Clave Privada"
*   Asegúrate de que estás copiando el texto completo, incluyendo las cabeceras `-----BEGIN...` y `-----END...`.
*   Verifica que la clave no esté cifrada con contraseña. El programa requiere la clave privada sin contraseña/passphrase.

### 2. El sistema dice "El certificado (.pem) no coincide con la clave privada (.key) provista"
*   Esto ocurre cuando subes un certificado que fue generado con un CSR diferente.
*   **Solución:** Debes utilizar la misma clave privada `.key` con la que ejecutaste el comando `openssl req` en el Paso 1. Si no la tienes, genera una clave privada y un CSR nuevos y vuelve a realizar el proceso en AFIP.

### 3. El sistema conecta con éxito pero al facturar lanza "Punto de Venta no habilitado"
*   Verifica en la web de AFIP (en el servicio "Registro Único Tributario" o "Autorización de Puntos de Venta") que el punto de venta que configuraste esté configurado para el tipo de emisión **"Factura Electrónica - Web Services"**. No sirve un punto de venta tipo "Factuweb" o "Controlador Fiscal".
