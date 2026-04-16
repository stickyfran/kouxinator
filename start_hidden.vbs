Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
strPath = FSO.GetParentFolderName(WScript.ScriptFullName)

' Generar certificado SSL si no existe
If Not FSO.FileExists(strPath & "\ssl\fullchain.pem") Then
    WshShell.Run "cmd /c cd /d """ & strPath & """ && .\venv\Scripts\activate.bat && python generate_ssl_cert.py", 0, True
End If

' Iniciar servidor con HTTPS (ventana oculta)
WshShell.Run "cmd /c cd /d """ & strPath & """ && .\venv\Scripts\activate.bat && python manage.py runserver_plus --cert-file ssl\fullchain.pem --key-file ssl\key.pem --nopin --reloader-type watchdog", 0, False
