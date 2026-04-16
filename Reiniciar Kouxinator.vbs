Set WshShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)

' 1. Matar instancias existentes de python.exe
' /F fuerza el cierre, /IM es el nombre de la imagen, /T cierra procesos hijos
' Usamos , 0, True para que se ejecute oculto y el script espere a que termine de cerrar todo
On Error Resume Next
WshShell.Run "taskkill /F /IM python.exe /T", 0, True
On Error GoTo 0

' 2. Iniciar el servidor con la nueva lógica
WshShell.Run "cmd /c cd /d """ & strPath & """ && " & _
    "echo ======================================== && " & _
    "echo   KOUXINATOR - Iniciando servidor... && " & _
    "echo ======================================== && " & _
    "echo. && " & _
    "call .\venv\Scripts\activate.bat && " & _
    "echo Aplicando migraciones pendientes... && " & _
    "python manage.py migrate --run-syncdb 2>nul && " & _
    "echo. && " & _
    "if not exist ""ssl\fullchain.pem"" ( " & _
    "    echo Generando certificado SSL autofirmado... && " & _
    "    python generate_ssl_cert.py && " & _
    "    echo. " & _
    ") && " & _
    "echo Servidor corriendo en: https://127.0.0.1:8000 && " & _
    "echo Presiona Ctrl+C para detener. && " & _
    "echo. && " & _
    "python manage.py runserver_plus --cert-file ssl\fullchain.pem --key-file ssl\key.pem --nopin --reloader-type watchdog && " & _
    "pause", 0, False
