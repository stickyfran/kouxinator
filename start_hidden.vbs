Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
strPath = FSO.GetParentFolderName(WScript.ScriptFullName)

' Generar certificado SSL si no existe
If Not FSO.FileExists(strPath & "\ssl\cert.pem") Then
    WshShell.Run "cmd /c cd /d """ & strPath & """ && .\venv\Scripts\activate.bat && python generate_ssl_cert.py", 0, True
End If

' Iniciar servidor con HTTPS (ventana oculta)
WshShell.Run "cmd /c cd /d """ & strPath & """ && .\venv\Scripts\activate.bat && python manage.py runserver_plus --cert-file ssl\cert.pem --key-file ssl\key.pem --nopin", 0, False
