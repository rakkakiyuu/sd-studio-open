Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root
shell.Run Chr(34) & root & "\comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe" & Chr(34) & " -I " & Chr(34) & root & "\portable.py" & Chr(34), 0, False
