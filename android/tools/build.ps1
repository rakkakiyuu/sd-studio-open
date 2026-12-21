# 出一个能装的 APK。不用 Gradle —— 这个壳没有第三方依赖，
# 直接用 build-tools 里的 aapt2 / d8 / zipalign / apksigner 走一遍就够了，
# 省掉 AGP 和 Maven 那几百 MB 的下载。
#
# 从当前仓库的 Android 源码和 client/web 构建 APK。
# 使用现有发行密钥，密码通过 SD_STUDIO_SIGNING_PASS 提供。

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
    throw '需要提供现有 Android 发行密钥和 SD_STUDIO_SIGNING_PASS'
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
    throw 'SDK 缺少 Android 平台或 build-tools'
}

$aapt2 = $tools.Tool
$buildToolsDir = $tools.Dir
$androidJar = $platform.Tool
$d8 = $d8.Tool
$zipalign = $zipalign.Tool
$apksigner = $apksigner.Tool
$javac = Join-Path $JavaHome 'bin\javac.exe'
if (-not (Test-Path -LiteralPath $javac)) { throw "找不到 javac：$javac" }

$env:JAVA_HOME = $JavaHome
$env:PATH = (Join-Path $JavaHome 'bin') + ';' + $buildToolsDir + ';' + $env:PATH

# 从 MainActivity.java 读取版本号，保证 APK 与「关于」页一致。
$mainSource = Join-Path $app 'src\com\sdstudio\mobile\MainActivity.java'
$match = Select-String -LiteralPath $mainSource -Pattern 'SHELL_VERSION\s*=\s*(\d+)' | Select-Object -First 1
$nameMatch = Select-String -LiteralPath $mainSource -Pattern 'SHELL_VERSION_NAME\s*=\s*"([^"]+)"' | Select-Object -First 1
if (!$match -or !$nameMatch) { throw 'Android 源码缺少 APK 版本标识' }
$Version = [int]$match.Matches[0].Groups[1].Value
$VersionName = $nameMatch.Matches[0].Groups[1].Value

if (Test-Path -LiteralPath $build) { throw "请为本次构建指定新的临时目录：$build" }
$gen = Join-Path $build 'gen'
$classes = Join-Path $build 'classes'
$dexDir = Join-Path $build 'dex'
New-Item -ItemType Directory -Force -Path $gen, $classes, $dexDir | Out-Null

Write-Host "[1/6] 编译资源（aapt2 compile）"
$resZip = Join-Path $build 'res.zip'
& $aapt2 compile --dir (Join-Path $app 'res') -o $resZip
if ($LASTEXITCODE -ne 0) { throw 'aapt2 compile 失败' }

Write-Host "[2/6] 链接资源 + 生成 R.java（aapt2 link）"
# 页面和词库随 APK 安装，正式 web 源码是唯一来源。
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
if ($LASTEXITCODE -ne 0) { throw 'aapt2 link 失败' }

Write-Host "[3/6] 编译 Java（javac）"
$sources = @()
$sources += Get-ChildItem -LiteralPath (Join-Path $app 'src') -Recurse -Filter *.java |
    ForEach-Object { $_.FullName }
$sources += Get-ChildItem -LiteralPath $gen -Recurse -Filter *.java | ForEach-Object { $_.FullName }
# Java 的报错默认跟着系统语言走（这台机器是日文/中文代码页），换成英文更好读。
$env:JAVA_TOOL_OPTIONS = '-Duser.language=en -Duser.country=US'
# 用 --release 8 + classpath（不用 -bootclasspath）：android.jar 当 classpath 提供
# android.* 的 API，java.* 走 JDK 8 的签名，lambda 才能找到 LambdaMetafactory。
& $javac -encoding UTF-8 --release 8 -nowarn -classpath $androidJar -d $classes @sources
Remove-Item Env:\JAVA_TOOL_OPTIONS -ErrorAction SilentlyContinue
if ($LASTEXITCODE -ne 0) { throw 'javac 编译失败' }

Write-Host "[4/6] 转成 dex（d8）"
$classFiles = Get-ChildItem -LiteralPath $classes -Recurse -Filter *.class | ForEach-Object { $_.FullName }
# d8.bat 经 cmd.exe 启动，长安装路径乘以全部 class 文件会超过命令行上限。
# D8 原生支持参数文件，避免构建目录的长度影响打包。
$dexArgs = Join-Path $build 'd8-inputs.txt'
[System.IO.File]::WriteAllLines($dexArgs, ($classFiles | ForEach-Object {
    $_.Replace('\','/')
}), (New-Object System.Text.UTF8Encoding($false)))
& $d8 --release --lib $androidJar --min-api 29 --output $dexDir "@$dexArgs"
if ($LASTEXITCODE -ne 0) { throw 'd8 失败' }

Write-Host "[5/6] 把 classes.dex 塞进 APK 并对齐（zipalign）"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open($unsigned, 'Update')
try {
    [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
        $zip, (Join-Path $dexDir 'classes.dex'), 'classes.dex', 'Optimal') | Out-Null
    # aapt2 在 Windows 上会把 -A 目录中的资源名写成反斜杠，Android
    # AssetManager 因而找不到 studio/index.html。改为按明确的正斜杠名称加入。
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
if ($LASTEXITCODE -ne 0) { throw 'zipalign 失败' }

Write-Host "[6/6] 签名（apksigner）"
$apkName = "sd-shell-$Version.apk"
$signed = Join-Path $build $apkName
& $apksigner sign --ks $KeyStore --ks-key-alias $KeyAlias `
    --ks-pass env:SD_STUDIO_SIGNING_PASS --key-pass env:SD_STUDIO_SIGNING_PASS `
    --out $signed $aligned
if ($LASTEXITCODE -ne 0) { throw 'apksigner 签名失败' }
$verifyLines = & $apksigner verify --print-certs $signed
if ($LASTEXITCODE -ne 0) { throw 'APK 签名校验失败' }
$verifyLines | Select-Object -First 4

if ($NoPublish) {
    Write-Host ''
    Write-Host "打包完成（-NoPublish：未改动 dist\\android）：$signed"
    Write-Host '主审验收后再决定是否复制到分发目录并更新 latest.json。'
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
# 别用 Set-Content -Encoding UTF8：PowerShell 5.1 会写 BOM，服务端 json 解析会直接失败，
# 版本号就没了，手机端会显示「已经是最新的」（2026-09-28 踩过）。
$manifest = Join-Path $dist 'latest.json'
[System.IO.File]::WriteAllText($manifest, ($info | ConvertTo-Json),
    (New-Object System.Text.UTF8Encoding($false)))

Write-Host ''
Write-Host "打包完成：$signed"
Write-Host "已放到分发目录：$published"
Write-Host '手机端「检查壳更新」就能看到它（前提是客户端在跑）。'
