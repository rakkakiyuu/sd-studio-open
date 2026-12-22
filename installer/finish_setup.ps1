param([Parameter(Mandatory=$true)][string]$Root,[string]$ShortcutDirectory='',[switch]$Remove)
$ErrorActionPreference='Stop'
$installRoot=(Resolve-Path -LiteralPath $Root).Path
if(-not (Test-Path -LiteralPath (Join-Path $installRoot 'release-identity.json'))){throw 'SD Studio installation not found'}
if(-not $ShortcutDirectory){$ShortcutDirectory=[Environment]::GetFolderPath('Desktop')}
$shortcutPath=Join-Path $ShortcutDirectory 'SD Studio.lnk'
if (-not ('StudioShortcut' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot 'StudioShortcut.cs')
}
if ($Remove) {
    [StudioShortcut]::Update($installRoot, $shortcutPath, $true)
} else {
    [StudioShortcut]::Create($installRoot, $ShortcutDirectory)
}
