param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
$bytes = [IO.File]::ReadAllBytes($Setup)
$type = [Reflection.Assembly]::Load($bytes).GetType('SDStudioSetup.Setup', $true)
$read = $type.GetMethod('ReadPackageFile', [Reflection.BindingFlags]'Static,NonPublic')
$plain = $read.Invoke($null, @($Setup))
# Structural fixture only. No signature is generated or trusted.
$pe = [BitConverter]::ToInt32($bytes, 60)
$entry = $pe + 24 + 112 + 4*8
if ([BitConverter]::ToUInt16($bytes, $pe+24) -ne 523) { throw 'Expected PE32+' }
if ($bytes.Length % 8) { throw 'Missing PE certificate alignment' }
[BitConverter]::GetBytes([int]$bytes.Length).CopyTo($bytes, $entry)
[BitConverter]::GetBytes([int]16).CopyTo($bytes, $entry+4)
$fixture = Join-Path $Work 'footer.fixture'
[IO.File]::WriteAllBytes($fixture, [byte[]]($bytes + [byte[]](16,0,0,0,0,2,2,0,0,0,0,0,0,0,0,0)))
$wrapped = $read.Invoke($null, @($fixture.ToString()))
if (!$wrapped.core_sha256 -or $wrapped.core_sha256 -ne $plain.core_sha256) { throw 'Wrong package' }
[IO.File]::WriteAllBytes($fixture, $bytes)
try { $read.Invoke($null, @($fixture.ToString())); throw 'Accepted a truncated certificate table' }
catch [System.Management.Automation.MethodInvocationException] {
    if ($_.Exception.InnerException -isnot [IO.InvalidDataException]) { throw }
}
'PASS PE footer, certificate table and truncation'
