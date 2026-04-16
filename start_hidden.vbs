Set WshShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)

' 1. Matar instancias existentes de python.exe
' /F fuerza el cierre, /IM es el nombre de la imagen, /T cierra procesos hijos
' Usamos , 0, True para que se ejecute oculto y el script espere a que termine de cerrar todo
On Error Resume Next
WshShell.Run "taskkill /F /IM python.exe /T", 0, True
On Error GoTo 0

' 2. Iniciar el servidor normalmente
WshShell.Run "cmd /c cd /d """ & strPath & """ && .\venv\Scripts\activate.bat && python manage.py runserver", 0, False
