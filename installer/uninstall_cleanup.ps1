param(
 [Parameter(Mandatory=$true)][string]$Root,
 [string]$Modules='',
 [switch]$DataOnly,
 [switch]$FinalizeRoot,
 [string]$ModuleCatalog='',
 [string]$RuntimeCatalog='',
 [string]$PristineRuntime='',
 [string]$RequestId=''
)
$ErrorActionPreference='Stop'
$target=[IO.Path]::GetFullPath($Root).TrimEnd('\')
if ($target -eq [IO.Path]::GetPathRoot($target).TrimEnd('\')) { throw 'Refusing drive root' }
if (!(Test-Path -LiteralPath $target)) { exit 0 }
if ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing redirected root' }
$prefix=$target+'\'
function Owned-Path([string]$Relative) {
 if ([IO.Path]::IsPathRooted($Relative) -or $Relative.Contains(':') -or ($Relative.Replace('\','/').Split('/') -contains '..')) { throw 'Unsafe cleanup path' }
 $path=[IO.Path]::GetFullPath((Join-Path $target $Relative))
 if (!$path.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Cleanup outside installation' }
 $parent=[IO.Path]::GetDirectoryName($path)
 while ($parent -and $parent -ne $target) {
  if ((Test-Path -LiteralPath $parent) -and ([IO.File]::GetAttributes($parent) -band [IO.FileAttributes]::ReparsePoint)) { return $null }
  $parent=[IO.Path]::GetDirectoryName($parent)
 }
 return $path
}
function Remove-Selected([string]$Path) {
 if (!(Test-Path -LiteralPath $Path)) { return }
 $attributes=[IO.File]::GetAttributes($Path)
 if ($attributes -band [IO.FileAttributes]::ReparsePoint) {
  if ($attributes -band [IO.FileAttributes]::Directory) { [IO.Directory]::Delete($Path,$false) } else { [IO.File]::Delete($Path) }
  return
 }
 if ($attributes -band [IO.FileAttributes]::Directory) {
  foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($Path)) { Remove-Selected $entry }
  [IO.Directory]::Delete($Path,$false)
 } else { [IO.File]::SetAttributes($Path,[IO.FileAttributes]::Normal);[IO.File]::Delete($Path) }
}
function Remove-EmptyParents([string]$Directory) {
 while ($Directory.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {
  if ([IO.Directory]::Exists($Directory)) {
   if (([IO.File]::GetAttributes($Directory) -band [IO.FileAttributes]::ReparsePoint) -or
       ([IO.Directory]::EnumerateFileSystemEntries($Directory) | Select-Object -First 1)) { return }
   [IO.Directory]::Delete($Directory,$false)
  }
  $Directory=[IO.Path]::GetDirectoryName($Directory)
 }
}
function Remove-EmptyTree([string]$Directory) {
 if (!(Test-Path -LiteralPath $Directory)) { return }
 $attr=[IO.File]::GetAttributes($Directory)
 if (($attr -band [IO.FileAttributes]::ReparsePoint) -or !($attr -band [IO.FileAttributes]::Directory)) { return }
 foreach ($entry in @([IO.Directory]::EnumerateFileSystemEntries($Directory))) {
  $childAttr=[IO.File]::GetAttributes($entry)
  if (($childAttr -band [IO.FileAttributes]::Directory) -and !($childAttr -band [IO.FileAttributes]::ReparsePoint)) {
   Remove-EmptyTree $entry
  }
 }
 if (!([IO.Directory]::EnumerateFileSystemEntries($Directory) | Select-Object -First 1)) {
  [IO.Directory]::Delete($Directory,$false)
 }
}
function File-Sha256([string]$Path) {
 $sha=[Security.Cryptography.SHA256]::Create()
 try {
  $stream=[IO.File]::OpenRead($Path)
  try { return ([BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()) }
  finally { $stream.Dispose() }
 } finally { $sha.Dispose() }
}
$installer=Owned-Path 'installer'
$request=Owned-Path 'installer/uninstall-request.json'
$chosen=@($Modules.Split(',') | Where-Object { $_ })
if (!$Modules -and $RequestId -and $request -and (Test-Path -LiteralPath $request)) {
 $intent=Get-Content -LiteralPath $request -Encoding UTF8 -Raw | ConvertFrom-Json
 if ($intent.nonce -ne $RequestId -or $intent.product -ne 'sd-studio' -or [IO.Path]::GetFullPath([string]$intent.root).TrimEnd('\') -ne $target) { throw 'Uninstall intent belongs to another installation' }
 $chosen=@($intent.data_modules)
}
if (!$ModuleCatalog) { $ModuleCatalog=Owned-Path 'installer/data-modules.json' }
$catalog=@{}
if ($ModuleCatalog -and (Test-Path -LiteralPath $ModuleCatalog)) {
 foreach ($module in ((Get-Content -LiteralPath $ModuleCatalog -Encoding UTF8 -Raw | ConvertFrom-Json).modules)) { $catalog[[string]$module.id]=$module }
}
foreach ($id in $chosen) { if (!$catalog.ContainsKey([string]$id)) { throw ('Unknown data module: '+$id) } }
# Resolve every selected path before deleting anything.
$selectedPaths=@()
foreach ($id in $chosen) { foreach ($relative in $catalog[[string]$id].paths) { $path=Owned-Path ([string]$relative);if($path){$selectedPaths+=$path} } }
foreach ($path in $selectedPaths) { Remove-Selected $path }
 if (!$DataOnly) {
  $comfyPortable=Owned-Path 'comfyui/ComfyUI_windows_portable'
  if ($comfyPortable -and [IO.Directory]::Exists($comfyPortable) -and !([IO.File]::GetAttributes($comfyPortable) -band [IO.FileAttributes]::ReparsePoint)) {
   foreach ($sub in @('python_embeded','update')) {
    $p=Owned-Path ('comfyui/ComfyUI_windows_portable/'+$sub)
    if ($p) { Remove-Selected $p }
   }
   foreach ($entry in @([IO.Directory]::EnumerateFileSystemEntries($comfyPortable))) {
    if ([IO.Path]::GetFileName($entry) -ne 'ComfyUI') { Remove-Selected $entry }
   }
   $comfyApp=Owned-Path 'comfyui/ComfyUI_windows_portable/ComfyUI'
   if ($comfyApp -and [IO.Directory]::Exists($comfyApp) -and !([IO.File]::GetAttributes($comfyApp) -band [IO.FileAttributes]::ReparsePoint)) {
    foreach ($entry in @([IO.Directory]::EnumerateFileSystemEntries($comfyApp))) {
     if ([IO.Path]::GetFileName($entry) -ne 'models') { Remove-Selected $entry }
    }
   }
   Remove-EmptyTree (Owned-Path 'comfyui')
  }
  # Upgrading from old versions may leave Android distribution packages outside the native uninstall record.
 $androidDist=Owned-Path 'client/dist/android'
 if ($androidDist -and [IO.Directory]::Exists($androidDist) -and
     !([IO.File]::GetAttributes($androidDist) -band [IO.FileAttributes]::ReparsePoint)) {
  foreach ($apk in [IO.Directory]::EnumerateFiles($androidDist,'sd-shell-*.apk')) {
   if ([IO.Path]::GetFileName($apk) -match '^sd-shell-[1-9][0-9]*\.apk$') { Remove-Selected $apk }
  }
 }
 if (!$RuntimeCatalog) { $RuntimeCatalog=Owned-Path 'installer/runtime-assets.json' }
 if ($RuntimeCatalog -and (Test-Path -LiteralPath $RuntimeCatalog)) {
  $runtime=Get-Content -LiteralPath $RuntimeCatalog -Encoding UTF8 -Raw | ConvertFrom-Json
  foreach ($package in $runtime.packages) { foreach ($file in $package.files) {
   $relative=[string]$file.path
   if (!$relative.StartsWith('comfyui/ComfyUI_windows_portable/python_embeded/Lib/site-packages/',[StringComparison]::Ordinal)) { throw 'Invalid runtime asset path' }
   $path=Owned-Path $relative
   if ($path -and (Test-Path -LiteralPath $path -PathType Leaf)) { Remove-Selected $path }
   if ($path -and (Test-Path -LiteralPath ($path+'.sdstudio-part') -PathType Leaf)) { Remove-Selected ($path+'.sdstudio-part') }
     if ($path) { Remove-EmptyParents ([IO.Path]::GetDirectoryName($path)) }
  } }
 }
 function Clear-Generated([string]$Directory,[bool]$Partial) {
  if (!(Test-Path -LiteralPath $Directory)) { return }
  if ([IO.File]::GetAttributes($Directory) -band [IO.FileAttributes]::ReparsePoint) { return }
  foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($Directory)) {
   $attr=[IO.File]::GetAttributes($entry)
   if ($attr -band [IO.FileAttributes]::ReparsePoint) { continue }
   if ($attr -band [IO.FileAttributes]::Directory) {
    if ($entry -eq (Join-Path $target 'client\data')) { continue }
    Clear-Generated $entry $Partial
   } elseif ([IO.Path]::GetExtension($entry) -in '.pyc','.pyo' -or ($Partial -and $entry.EndsWith('.sdstudio-part'))) { [IO.File]::Delete($entry) }
  }
 }
 foreach ($name in 'runtime','backend','client','comfyui','__pycache__') { $path=Owned-Path $name;if($path){Clear-Generated $path ($name -in 'backend','comfyui')} }
 foreach ($name in 'README.txt','README.zh-CN.txt','README.ja-JP.txt','INSTALLATION-INCOMPLETE','installed-build.txt','Uninstall.exe','SD-Studio-Tag-Reference-1.0-Beta.xlsx','installer/install-options.json','installer/uninstall-request.json','installer/setup.log','installer/setup.log.core.log','installer/logs','installer/.downloads') {
  $path=Owned-Path $name;if($path){Remove-Selected $path}
 }
 # The native engine may leave its original launcher after its worker exits.
 # Only retire that exact owned launcher after both ownership/log files are gone.
 if (!(Test-Path -LiteralPath (Join-Path $target 'installed-product.txt')) -and $installer -and (Test-Path -LiteralPath $installer)) {
  foreach ($file in [IO.Directory]::EnumerateFiles($installer,'unins*.exe')) {
   if ([IO.Path]::GetFileName($file) -match '^unins[0-9]{3}\.exe$' -and !(Test-Path -LiteralPath ([IO.Path]::ChangeExtension($file,'.dat')))) {
    for ($attempt=0; $attempt -lt 15; $attempt++) {
     try { Remove-Selected $file; break } catch { Start-Sleep -Milliseconds 150 }
    }
   }
  }
 }
}
# Retained-data identity permits reinstallation after a selected settings reset.
function Has-AnyFile([string]$Directory, $IgnorePaths = $null) {
 if ([IO.File]::GetAttributes($Directory) -band [IO.FileAttributes]::ReparsePoint) { return $false }
 foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($Directory)) {
  $attr=[IO.File]::GetAttributes($entry)
  if ($attr -band [IO.FileAttributes]::ReparsePoint) { continue }
  if (!($attr -band [IO.FileAttributes]::Directory)) {
   if ($IgnorePaths -and $IgnorePaths.Contains($entry)) { continue }
   return $true
  }
  if (Has-AnyFile $entry $IgnorePaths) { return $true }
 }
 return $false
}
$dataRoots=@('client/data','backend/models','backend/embeddings','backend/outputs','comfyui/ComfyUI_windows_portable/ComfyUI/models','comfyui/runtime','out','cache')
if ($FinalizeRoot -and !$DataOnly) {
 $initialConfig=Owned-Path 'installer/initial-config.json'
 $pristine=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
 function Add-PristinePaths($Hashes, [string[]]$Allowed) {
  foreach ($rel in $Allowed) {
   $expected=$Hashes.$rel
   if (!$expected) { continue }
   $full=Owned-Path $rel
   if ($full -and (Test-Path -LiteralPath $full -PathType Leaf) -and
       !([IO.File]::GetAttributes($full) -band [IO.FileAttributes]::ReparsePoint) -and
       (File-Sha256 $full) -eq ([string]$expected).ToLowerInvariant()) {
    [void]$pristine.Add($full)
   }
  }
 }
 if ($initialConfig -and (Test-Path -LiteralPath $initialConfig -PathType Leaf) -and
     !([IO.File]::GetAttributes($initialConfig) -band [IO.FileAttributes]::ReparsePoint)) {
  $allowedInitial=@('client/data/bundle-state.json','client/data/settings.json','client/data/web-ui-language.txt')
  try {
   $record=Get-Content -LiteralPath $initialConfig -Encoding UTF8 -Raw | ConvertFrom-Json
   if ($record.product -eq 'sd-studio' -and [IO.Path]::GetFullPath([string]$record.root).TrimEnd('\') -eq $target -and $record.files) {
    Add-PristinePaths $record.files $allowedInitial
   }
  } catch {}
  Remove-Selected $initialConfig
 }
 if ($PristineRuntime -and (Test-Path -LiteralPath $PristineRuntime -PathType Leaf)) {
  try {
   $hashes=Get-Content -LiteralPath $PristineRuntime -Encoding UTF8 -Raw | ConvertFrom-Json
   $allowedRuntime=@('client/data/gallery.db','client/data/logs/client.log','client/data/logs/client.err.log',
     'client/data/logs/client.pid','client/data/logs/client-quit.marker',
     'client/data/logs/guard.log','client/data/logs/launcher.log','client/data/logs/tray.log')
   Add-PristinePaths $hashes $allowedRuntime
  } catch {}
 }
 if ($pristine.Count -gt 0) {
   $hasRealData=$false
   foreach ($relative in $dataRoots) {
    $path=Owned-Path $relative
    if ($path -and (Test-Path -LiteralPath $path) -and !([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint)) {
     if (Has-AnyFile $path $pristine) { $hasRealData=$true; break }
    }
   }
   if (!$hasRealData) {
    foreach ($full in $pristine) { Remove-Selected $full }
   }
 }
}
$hasData=$false
foreach ($relative in $dataRoots) {
 $path=Owned-Path $relative
 if ($path -and (Test-Path -LiteralPath $path) -and !([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint)) {
  if (Has-AnyFile $path) { $hasData=$true;break }
 }
}
$receipt=Owned-Path 'retained-data.json'
if ($hasData -and (!$DataOnly -or (Test-Path -LiteralPath $receipt))) {
 @{product='sd-studio';root=$target;kind='retained-user-data';schema=1} | ConvertTo-Json | Set-Content -LiteralPath $receipt -Encoding UTF8
} elseif (!$hasData -and (Test-Path -LiteralPath $receipt)) { [IO.File]::Delete($receipt) }
if ($DataOnly -and $request -and (Test-Path -LiteralPath $request)) { [IO.File]::Delete($request) }
foreach ($path in $selectedPaths) { Remove-EmptyParents ([IO.Path]::GetDirectoryName($path)) }
foreach ($relative in 'client/dist/android','client/data','client','installer','backend','comfyui','runtime','__pycache__') {
 $path=Owned-Path $relative
 if ($path) { Remove-EmptyTree $path; Remove-EmptyParents ([IO.Path]::GetDirectoryName($path)) }
}
if ($FinalizeRoot -and !$DataOnly) {
 $owner=Owned-Path '.sd-studio-created-root'
 if ($owner -and (Test-Path -LiteralPath $owner -PathType Leaf) -and
     !([IO.File]::GetAttributes($owner) -band [IO.FileAttributes]::ReparsePoint) -and
     [IO.File]::ReadAllText($owner).Trim() -eq $target) {
  $remaining=[IO.Directory]::EnumerateFileSystemEntries($target) | Where-Object { $_ -ne $owner } | Select-Object -First 1
  if (!$remaining) { [IO.File]::Delete($owner); [IO.Directory]::Delete($target,$false) }
 }
}
Write-Output 'CLEANUP_COMPLETE'
