Set WshShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)

' 1. Matar instancias existentes de python.exe
On Error Resume Next
WshShell.Run "taskkill /F /IM python.exe /T", 0, True
On Error GoTo 0

' 2. Iniciar el servidor ejecutando start.bat
' Cambiar a oculto (0) si no quieres ver la ventana, o cambiar a 1 para verla
WshShell.Run "cmd /c cd /d """ & strPath & """ && call start.bat", 0, False
