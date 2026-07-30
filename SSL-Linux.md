# Configuración de Certificado SSL CA en Linux y Firefox

Guía para confiar en el certificado certificado CA autofirmado de desarrollo en Linux y Firefox.

---

## Opción 1: Habilitar la confianza automática del almacén del sistema (Recomendado)

Firefox en Linux puede confiar automáticamente en los certificados instalados en el sistema operativo si activas esta opción:

1. **Instalar la CA en el sistema Linux** (ejecuta en la terminal):
   ```bash
   sudo cp ssl/ca.pem /usr/local/share/ca-certificates/koux-flexible-ca.crt
   sudo update-ca-certificates
   ```

2. **Activar la opción en Firefox**:
   * En la barra de direcciones de Firefox, escribe `about:config` y presiona Enter.
   * Haz clic en **Aceptar el riesgo y continuar**.
   * Busca la preferencia: `security.enterprise_roots.enabled`
   * Cámbiala a **`true`** (haciendo doble clic sobre ella).
   * Reinicia Firefox.

---

## Opción 2: Importar manualmente el archivo CA directamente en Firefox

Si prefieres agregarlo únicamente a Firefox de forma manual:

1. Abre **Firefox** y ve a la configuración de Privacidad:
   * Escribe en la barra de direcciones: `about:preferences#privacy`
2. Desplázate hasta la sección **Seguridad** -> **Certificados** y haz clic en **Ver certificados...** (*View Certificates*).
3. Selecciona la pestaña **Autoridades** (*Authorities*).
4. Haz clic en **Importar...** (*Import*).
5. Selecciona el archivo de la CA ubicado en tu proyecto:
   ```text
   ssl/ca.pem
   ```
   *(Si la carpeta `ssl/` aún no existe, ejecuta `./start.sh` o `python generate_ssl_cert.py` para generarlo).*
6. Marca la casilla **"Confiar en esta CA para identificar sitios web"** (*Trust this CA to identify websites*).
7. Haz clic en **Aceptar**.
