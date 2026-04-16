' VBS Script to run PowerShell with visible window
' This is useful for debugging and seeing error messages

Set objFSO = CreateObject("Scripting.FileSystemObject")
strScriptDir = objFSO.GetParentFolderName(WScript.ScriptFullName)

' Create shell object
Set objShell = CreateObject("WScript.Shell")

' Run PowerShell with the start-server.ps1 script
' -NoProfile: Don't load profile
' -ExecutionPolicy Bypass: Allow script execution
' 1: Normal window
' true: Wait for completion
objShell.Run "powershell -NoProfile -ExecutionPolicy Bypass -File """ & strScriptDir & "\start-server.ps1""", 1, true
