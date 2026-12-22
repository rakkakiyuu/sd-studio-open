param(
    [Parameter(Mandatory)][string]$Work,
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$Jdk = $env:JAVA_HOME_17_X64,
    [string]$SignedApk,
    [string]$SevenZipArchive
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot)
$Work = [IO.Path]::GetFullPath($Work)
if (Test-Path $Work) { throw 'Build requires a new scratch directory' }
New-Item -ItemType Directory "$Work/out","$Work/sdk/platforms","$Work/sdk/build-tools" | Out-Null
$env:SD_STUDIO_DATA_DIR = "$Work/profile"
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:JAVA_HOME = $Jdk
$env:PATH = "$Jdk/bin;$env:PATH"
$identity = Get-Content release-identity.json | ConvertFrom-Json
$version = $identity.public_version
$apk = "sd-shell-$($identity.android_version_code).apk"
$stem = "SD-Studio-$version"
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Expected stable release version' }
function Assert-Hash($Path, $Digest) {
    if ((Get-FileHash -LiteralPath $Path).Hash -ne $Digest) { throw "Unexpected hash for $Path" }
}

python ci/verify.py
python tests/test_business.py
python tests/test_gallery_page.py
python installer/pack/test_release.py
& ./tests/test_shortcut.ps1 -Work $Work
Get-ChildItem client/web/*.js | ForEach-Object { node --check $_.FullName }
javac --release 8 -d "$Work/classes" android/app/src/com/sdstudio/mobile/ViewerSequence.java tests/ViewerSequenceTest.java
java -cp "$Work/classes" com.sdstudio.mobile.ViewerSequenceTest
python tests/test_library_ui.py --work $Work

# Do not allow newer side-by-side SDK versions to change the APK.
New-Item -ItemType Directory "$Work/sdk/platforms/android-34" | Out-Null
Copy-Item "$Sdk/platforms/android-34/android.jar" "$Work/sdk/platforms/android-34/"
Copy-Item "$Sdk/build-tools/34.0.0" "$Work/sdk/build-tools/34.0.0" -Recurse
$env:SD_STUDIO_SIGNING_PASS = [guid]::NewGuid().ToString('N')
try {
    keytool -genkeypair -alias ci -keystore "$Work/test.p12" -storepass:env SD_STUDIO_SIGNING_PASS -keypass:env SD_STUDIO_SIGNING_PASS -keyalg RSA -validity 2 -dname 'CN=Test only'
    & ./android/tools/build.ps1 -SdkRoot "$Work/sdk" -BuildDir "$Work/android" -JavaHome $Jdk -KeyStore "$Work/test.p12" -KeyAlias ci -NoPublish
} finally {
    Remove-Item Env:SD_STUDIO_SIGNING_PASS
}
$selected = "$Work/android/$apk"
if ($SignedApk) {
    $selected = (Resolve-Path -LiteralPath $SignedApk).Path
    $cert = & "$Work/sdk/build-tools/34.0.0/apksigner.bat" verify --print-certs $selected
    $signers = @($cert | Where-Object { $_ -match '^Signer #\d+ certificate SHA-256 digest:' })
    if ($signers.Count -ne 1 -or $signers[0] -notmatch 'digest: 682f4358926af246997158c389e394017ec4de9afa420c560d958cc759e3a6bd$') {
        throw 'Unexpected Android release certificate'
    }
}
python ci/verify.py "$Work/android/app-aligned.apk" $selected
$manifest = Get-Content client/dist/android/latest.json | ConvertFrom-Json
if ($manifest.versionName -ne $version -or $manifest.file -ne $apk -or $manifest.version -ne $identity.android_version_code) {
    throw 'Update latest.json for this release'
}
# This script runs only in a disposable checkout.
if (Test-Path "client/dist/android/$apk") { throw 'Refusing to overwrite an existing APK' }
Copy-Item -LiteralPath $selected -Destination "client/dist/android/$apk"
$manifest.size = (Get-Item $selected).Length
$manifest | ConvertTo-Json | Set-Content client/dist/android/latest.json -Encoding utf8NoBOM

if (!$SevenZipArchive) {
    $SevenZipArchive = "$Work/7z.exe"
    Invoke-WebRequest 'https://github.com/ip7z/7zip/releases/download/26.02/7z2602-x64.exe' -OutFile $SevenZipArchive
}
Assert-Hash $SevenZipArchive '6745fa76dc2ea031596d8678f6f6b99c3c1b435b4164a63485adbbc7b8d82ef0'
& (Get-Command 7z.exe -ErrorAction Stop).Source x $SevenZipArchive "-o$Work/tools" 7z.exe 7z.dll License.txt
Assert-Hash "$Work/tools/7z.exe" '83967f1b02b43c4efeda302795722c809e0e81b8307de73558d10484d5676a7d'
Assert-Hash "$Work/tools/7z.dll" '69fd4df057985c40e510e2fac182881c7f85e90aa13ec703f763a8fdb2ce61f8'
$notice = (Get-Content "$Work/tools/License.txt" -Raw).Trim().Replace("`r", "")
if ($notice -cne (Get-Content Licenses/7-Zip-License.txt -Raw).Trim().Replace("`r", "")) { throw '7-Zip notice changed' }
python client/tools/build_release.py
python installer/pack/build_setup.py --sevenzip "$Work/tools/7z.exe" --work "$Work/pack" --out "$Work/$stem-Setup.exe" --zip-out "$Work/$stem.zip"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tests/test_footer.ps1 -Setup "$Work/$stem-Setup.exe" -Work $Work
python ci/verify.py $Work
if ($SignedApk) {
    Copy-Item "$Work/$stem.zip" "$Work/out"
    "$((Get-FileHash "$Work/$stem.zip").Hash.ToLowerInvariant())  $stem.zip" | Set-Content "$Work/out/SHA256SUMS" -Encoding ascii
} else {
    Copy-Item "$Work/android/app-aligned.apk" "$Work/out/unsigned-$apk"
}
