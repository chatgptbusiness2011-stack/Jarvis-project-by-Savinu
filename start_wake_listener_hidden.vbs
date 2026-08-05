' Runs the wake listener with no visible window (used by Windows Startup).
Set sh = CreateObject("WScript.Shell")
folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = folder
sh.Run """" & folder & "\start_wake_listener_silent.bat""", 0, False
