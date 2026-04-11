' VBS Script to run PowerShell hidden
' This allows starting the server without a visible PowerShell window
' Useful for creating desktop shortcuts

Set objFSO = CreateObject("Scripting.FileSystemObject")
strScriptDir = objFSO.GetParentFolderName(WScript.ScriptFullName)

' Create shell object
Set objShell = CreateObject("WScript.Shell")

' Run PowerShell with the start-server.ps1 script
' -NoProfile: Don't load profile
' -ExecutionPolicy Bypass: Allow script execution
' 0: Hidden window
' true: Wait for completion
objShell.Run "powershell -NoProfile -ExecutionPolicy Bypass -File """ & strScriptDir & "\start-server.ps1""", 0, true
