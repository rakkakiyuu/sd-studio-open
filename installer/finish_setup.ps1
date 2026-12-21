param([Parameter(Mandatory=$true)][string]$Root,[string]$ShortcutDirectory='',[switch]$Remove)
$ErrorActionPreference='Stop'
$installRoot=(Resolve-Path -LiteralPath $Root).Path
if(-not (Test-Path -LiteralPath (Join-Path $installRoot 'release-identity.json'))){throw 'SD Studio installation not found'}
if(-not $ShortcutDirectory){$ShortcutDirectory=[Environment]::GetFolderPath('Desktop')}
$shortcutPath=Join-Path $ShortcutDirectory 'SD Studio.lnk'
$shell=New-Object -ComObject WScript.Shell
if($Remove -and -not (Test-Path -LiteralPath $shortcutPath)){return}
$link=$shell.CreateShortcut($shortcutPath)
$previousRuntime=Join-Path $installRoot 'runtime\pythonw.exe'
$currentRuntime=Join-Path $installRoot 'comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe'
if($Remove){
 if($link.TargetPath -and ([IO.Path]::GetFullPath($link.TargetPath) -in $currentRuntime,$previousRuntime) -and $link.Arguments.IndexOf((Join-Path $installRoot 'portable.py'),[StringComparison]::OrdinalIgnoreCase) -ge 0){Remove-Item -LiteralPath $shortcutPath -Force}
 return
}
if($link.TargetPath -and $link.TargetPath -notin $currentRuntime,$previousRuntime){throw 'An existing shortcut belongs to another installation'}
$link.TargetPath=$currentRuntime
$link.Arguments='-I "'+(Join-Path $installRoot 'portable.py')+'"'
$link.WorkingDirectory=$installRoot
$link.IconLocation=Join-Path $installRoot 'client\assets\tray.ico'
$link.Description='SD Studio'
$link.Save()
# Only remove the old Beta shortcut if it belongs to this installation.
$oldPath=Join-Path $ShortcutDirectory 'SD Studio 1.0 Beta.lnk'
if(Test-Path -LiteralPath $oldPath){
 $old=$shell.CreateShortcut($oldPath)
 if($old.TargetPath -in $currentRuntime,$previousRuntime -and $old.Arguments.IndexOf((Join-Path $installRoot 'portable.py'),[StringComparison]::OrdinalIgnoreCase) -ge 0){
  Remove-Item -LiteralPath $oldPath -Force
 }
}
