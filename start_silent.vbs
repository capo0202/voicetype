' Starts VoiceType without a console window (uses pythonw from PATH).
Set fso = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
objShell.CurrentDirectory = fso.GetParentFolderName(WScript.ScriptFullName)
objShell.Run "pythonw main.py", 0, False
