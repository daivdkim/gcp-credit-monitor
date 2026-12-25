Option Explicit

Dim fso, shell, scriptDir, localAppData, winDir, widgetPath, pythonw, candidate, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
widgetPath = fso.BuildPath(scriptDir, "widget.py")
localAppData = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%")
winDir = shell.ExpandEnvironmentStrings("%WINDIR%")

pythonw = ""
candidate = localAppData & "\Python\pythoncore-3.14-64\pythonw.exe"
If fso.FileExists(candidate) Then
    pythonw = candidate
End If

If pythonw = "" Then
    candidate = winDir & "\pyw.exe"
    If fso.FileExists(candidate) Then
        pythonw = candidate
    End If
End If

If pythonw = "" Then
    candidate = localAppData & "\Microsoft\WindowsApps\pythonw.exe"
    If fso.FileExists(candidate) Then
        pythonw = candidate
    End If
End If

If pythonw = "" Then
    pythonw = "pythonw.exe"
End If

shell.CurrentDirectory = scriptDir
cmd = """" & pythonw & """ """ & widgetPath & """"
shell.Run cmd, 0, False
