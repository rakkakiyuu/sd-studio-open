param([Parameter(Mandatory=$true)][string]$Work)
$ErrorActionPreference = 'Stop'
$workRoot = Join-Path (Resolve-Path $Work).Path ([guid]::NewGuid().ToString())
$desktop = Join-Path $workRoot 'Desktop'
$finish = Join-Path $PSScriptRoot '../installer/finish_setup.ps1'
$linkPath = Join-Path $desktop 'SD Studio.lnk'
New-Item -ItemType Directory -Path $desktop | Out-Null
$shell = New-Object -ComObject Shell.Application
foreach ($name in 'SD Studio',([string][char]0x6237 + [char]0xD55C + ' SD Studio')) {
    $root = Join-Path $workRoot $name
    $other = Join-Path $root 'other'
    New-Item -ItemType Directory -Path $other -Force | Out-Null
    foreach ($path in $root,$other) {
        Set-Content -LiteralPath (Join-Path $path 'release-identity.json') -Value '{}'
    }
    & $finish -Root $root -ShortcutDirectory $desktop
    & $finish -Root $root -ShortcutDirectory $desktop
    $link = $shell.Namespace($desktop).ParseName('SD Studio.lnk').GetLink
    if ($link.Path -ne (Join-Path $root 'comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe') -or
        $link.Arguments -ne ('-I "' + (Join-Path $root 'portable.py') + '"') -or
        [StudioShortcut]::WorkingDirectory($linkPath) -ne $root) { throw 'Invalid shortcut' }
    $blocked = $false
    try { & $finish -Root $other -ShortcutDirectory $desktop }
    catch { if ($_.Exception.Message -notmatch 'another installation') { throw }; $blocked = $true }
    if (!$blocked) { throw 'Replaced an unrelated shortcut' }
    & $finish -Root $other -ShortcutDirectory $desktop -Remove
    if (!(Test-Path -LiteralPath $linkPath)) { throw 'Removed an unrelated shortcut' }
    & $finish -Root $root -ShortcutDirectory $desktop -Remove
    if (Test-Path -LiteralPath $linkPath) { throw 'Owned shortcut not removed' }
}
'PASS create, update, Unicode round trip, foreign ownership, removal'
