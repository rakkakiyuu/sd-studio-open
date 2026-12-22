# Build an installable APK without Gradle using build-tools aapt2, d8, zipalign, and apksigner directly since the shell has no third-party dependencies, avoiding AGP and Maven downloads.
#
# Build the APK from the current repository Android sources and client/web using the existing release key whose password comes from SD_STUDIO_SIGNING_PASS.

param(
    [Parameter(Mandatory)][string]$SdkRoot,
    [Parameter(Mandatory)][string]$BuildDir,
    [Parameter(Mandatory)][string]$KeyStore,
    [string]$JavaHome = 'C:\Program Files\Microsoft\jdk-17.0.13.11-hotspot',
    [string]$KeyAlias = 'androiddebugkey',
    [switch]$NoPublish
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$repo = Split-Path -Parent $root
$app = Join-Path $root 'app'
$build = [IO.Path]::GetFullPath($BuildDir)
$dist = Join-Path $repo 'client/dist/android'
if (!(Test-Path -LiteralPath $KeyStore -PathType Leaf) -or !$env:SD_STUDIO_SIGNING_PASS) {
    throw 'Provide the existing Android keystore and SD_STUDIO_SIGNING_PASS'
}

function Find-Tool([string]$folder, [string]$name) {
    $base = Join-Path $SdkRoot $folder
    if (-not (Test-Path -LiteralPath $base)) { return $null }
    $dir = Get-ChildItem -LiteralPath $base -Directory | Sort-Object Name -Descending | Select-Object -First 1
    if (-not $dir) { return $null }
    $tool = Join-Path $dir.FullName $name
    if (Test-Path -LiteralPath $tool) { return @{ Tool = $tool; Dir = $dir.FullName } }
    return $null
}

$tools = Find-Tool 'build-tools' 'aapt2.exe'
$d8 = Find-Tool 'build-tools' 'd8.bat'
$zipalign = Find-Tool 'build-tools' 'zipalign.exe'
$apksigner = Find-Tool 'build-tools' 'apksigner.bat'
$platform = Find-Tool 'platforms' 'android.jar'

if (-not ($tools -and $d8 -and $zipalign -and $apksigner -and $platform)) {
    throw 'Android platform or build tools missing'
}

$aapt2 = $tools.Tool
$buildToolsDir = $tools.Dir
$androidJar = $platform.Tool
$d8 = $d8.Tool
$zipalign = $zipalign.Tool
$apksigner = $apksigner.Tool
$javac = Join-Path $JavaHome 'bin\javac.exe'
if (-not (Test-Path -LiteralPath $javac)) { throw "Missing javac: $javac" }

$env:JAVA_HOME = $JavaHome
$env:PATH = (Join-Path $JavaHome 'bin') + ';' + $buildToolsDir + ';' + $env:PATH

# Read the version from MainActivity.java so the APK and About page stay consistent.
$mainSource = Join-Path $app 'src\com\sdstudio\mobile\MainActivity.java'
$match = Select-String -LiteralPath $mainSource -Pattern 'SHELL_VERSION\s*=\s*(\d+)' | Select-Object -First 1
$nameMatch = Select-String -LiteralPath $mainSource -Pattern 'SHELL_VERSION_NAME\s*=\s*"([^"]+)"' | Select-Object -First 1
if (!$match -or !$nameMatch) { throw 'Missing Android version constants' }
$Version = [int]$match.Matches[0].Groups[1].Value
$VersionName = $nameMatch.Matches[0].Groups[1].Value

if (Test-Path -LiteralPath $build) { throw "Use a fresh build directory: $build" }
$gen = Join-Path $build 'gen'
$classes = Join-Path $build 'classes'
$dexDir = Join-Path $build 'dex'
New-Item -ItemType Directory -Force -Path $gen, $classes, $dexDir | Out-Null

Write-Host "[1/6] Compile resources"
$resZip = Join-Path $build 'res.zip'
& $aapt2 compile --dir (Join-Path $app 'res') -o $resZip
if ($LASTEXITCODE -ne 0) { throw 'aapt2 compile failed' }

Write-Host "[2/6] Link resources and generate R.java"
# Pages and the lexicon ship with the APK; the production web source is the single source of truth.
$assets = Join-Path $build 'assets'
$localPage = Join-Path $assets 'studio'
$localStatic = Join-Path $localPage 'static'
New-Item -ItemType Directory -Force -Path $localStatic | Out-Null
$webSource = Join-Path $repo 'client/web'
Copy-Item -LiteralPath (Join-Path $webSource 'index.html') -Destination (Join-Path $localPage 'index.html')
$runtimeFiles = Get-Content -LiteralPath (Join-Path $repo 'client/runtime-files.json') -Encoding utf8 | ConvertFrom-Json
foreach ($entry in $runtimeFiles) {
    if ($entry -notlike 'web/*' -or $entry -in @('web/index.html','web/pair.html')) { continue }
    if ($entry -notmatch '^web/[a-zA-Z0-9_.-]+$') { throw "Invalid web asset: $entry" }
    $asset = Get-Item -LiteralPath (Join-Path $repo "client/$entry")
    if ($asset.PSIsContainer -or $asset.LinkType) { throw "Invalid web asset: $entry" }
    Copy-Item -LiteralPath $asset.FullName -Destination (Join-Path $localStatic $asset.Name)
}
$appManifest = Join-Path $app 'AndroidManifest.xml'
$unsigned = Join-Path $build 'app-unsigned.apk'
& $aapt2 link -o $unsigned -I $androidJar `
    --manifest $appManifest `
    --java $gen --version-code $Version --version-name $VersionName $resZip
if ($LASTEXITCODE -ne 0) { throw 'aapt2 link failed' }

Write-Host "[3/6] Compile Java"
$sources = @()
$sources += Get-ChildItem -LiteralPath (Join-Path $app 'src') -Recurse -Filter *.java |
    ForEach-Object { $_.FullName }
$sources += Get-ChildItem -LiteralPath $gen -Recurse -Filter *.java | ForEach-Object { $_.FullName }
# Java errors default to the system locale, Japanese or Chinese code page on this machine, so switch to English for readability.
$env:JAVA_TOOL_OPTIONS = '-Duser.language=en -Duser.country=US'
# Use - -release 8 plus classpath instead of -bootclasspath so android.jar supplies android APIs while java APIs keep JDK 8 signatures and lambdas can find LambdaMetafactory.
& $javac -encoding UTF-8 --release 8 -nowarn -classpath $androidJar -d $classes @sources
Remove-Item Env:\JAVA_TOOL_OPTIONS -ErrorAction SilentlyContinue
if ($LASTEXITCODE -ne 0) { throw 'javac failed' }

Write-Host "[4/6] Convert to DEX"
$classFiles = Get-ChildItem -LiteralPath $classes -Recurse -Filter *.class | ForEach-Object { $_.FullName }
# d8.bat runs via cmd.exe and long install paths times all class files exceed the command-line limit, so D8 uses an argument file to keep build directory length from affecting packaging.
$dexArgs = Join-Path $build 'd8-inputs.txt'
[System.IO.File]::WriteAllLines($dexArgs, ($classFiles | ForEach-Object {
    $_.Replace('\','/')
}), (New-Object System.Text.UTF8Encoding($false)))
& $d8 --release --lib $androidJar --min-api 29 --output $dexDir "@$dexArgs"
if ($LASTEXITCODE -ne 0) { throw 'd8 failed' }

Write-Host "[5/6] Package and align APK"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open($unsigned, 'Update')
try {
    [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
        $zip, (Join-Path $dexDir 'classes.dex'), 'classes.dex', 'Optimal') | Out-Null
    # On Windows aapt2 writes asset names from the -A directory with backslashes, so Android AssetManager misses studio/index.html; add them with explicit forward-slash names.
    Get-ChildItem -LiteralPath $assets -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($assets.Length).TrimStart('\', '/')
        $entryName = 'assets/' + $relative.Replace('\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip, $_.FullName, $entryName, 'Optimal') | Out-Null
    }
} finally {
    $zip.Dispose()
}
$aligned = Join-Path $build 'app-aligned.apk'
& $zipalign -f 4 $unsigned $aligned
if ($LASTEXITCODE -ne 0) { throw 'zipalign failed' }

Write-Host "[6/6] Sign APK"
$apkName = "sd-shell-$Version.apk"
$signed = Join-Path $build $apkName
& $apksigner sign --ks $KeyStore --ks-key-alias $KeyAlias `
    --ks-pass env:SD_STUDIO_SIGNING_PASS --key-pass env:SD_STUDIO_SIGNING_PASS `
    --out $signed $aligned
if ($LASTEXITCODE -ne 0) { throw 'APK signing failed' }
$verifyLines = & $apksigner verify --print-certs $signed
if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed' }
$verifyLines | Select-Object -First 4

if ($NoPublish) {
    Write-Host ''
    Write-Host "Built without changing the distribution directory: $signed"
    Write-Host 'Review the APK before updating latest.json.'
    return
}

New-Item -ItemType Directory -Force -Path $dist | Out-Null
$published = Join-Path $dist "sd-shell-$Version.apk"
Copy-Item -LiteralPath $signed -Destination $published -Force
$info = [ordered]@{
    version     = $Version
    versionName = $VersionName
    file        = "sd-shell-$Version.apk"
    built_at    = (Get-Date).ToString('s')
    size        = (Get-Item -LiteralPath $published).Length
}
# Do not use Set-Content -Encoding UTF8 because PowerShell 5.1 writes a BOM that breaks server JSON parsing, loses the version, and makes the mobile app report it is up to date, as seen on 2026-09-28.
$manifest = Join-Path $dist 'latest.json'
[System.IO.File]::WriteAllText($manifest, ($info | ConvertTo-Json),
    (New-Object System.Text.UTF8Encoding($false)))

Write-Host ''
Write-Host "Built $signed"
Write-Host "Published $published"
Write-Host 'Check for updates on the phone while the desktop client is running.'
