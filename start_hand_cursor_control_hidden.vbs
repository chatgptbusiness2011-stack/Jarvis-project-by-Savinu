' Runs the hand cursor control background service with no visible window.
Set sh = CreateObject("WScript.Shell")
folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = folder
sh.Run """" & folder & "\start_hand_cursor_control_silent.bat""", 0, False
