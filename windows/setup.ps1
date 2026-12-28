# Laedt uv (Python und Pakete), ffmpeg und Deno (fuer YouTube) in den Ordner "tools".
# Am System wird nichts veraendert. Vorhandenes wird uebersprungen. Nur ASCII, sonst liest Windows es falsch.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # die Fortschrittsanzeige bremst Downloads stark
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$tools = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools'

# $sum: Pruefsumme oder Adresse der Datei, in der sie steht
function Get-Tool($name, $url, $sum, $files) {
    $target = Join-Path $tools $name
    if (-not ($files | Where-Object { -not (Test-Path (Join-Path $target $_)) })) { return }
    Write-Host "$name wird geladen ..."
    $temp = Join-Path $tools "$name.tmp"
    if (Test-Path $temp) { Remove-Item $temp -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $temp, $target | Out-Null
    $zip = Join-Path $temp 'download.zip'
    Invoke-WebRequest -UseBasicParsing $url -OutFile $zip
    if ($sum -like 'https:*') {
        $sumFile = Join-Path $temp 'download.sha256'
        Invoke-WebRequest -UseBasicParsing $sum -OutFile $sumFile
        $sum = [regex]::Match((Get-Content $sumFile -Raw), '[0-9A-Fa-f]{64}').Value
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $sum) { throw "$name ist beschaedigt angekommen. Bitte nochmal starten." }
    Expand-Archive $zip (Join-Path $temp 'files')
    foreach ($file in $files) {
        Get-ChildItem (Join-Path $temp 'files') -Recurse -Filter $file | Select-Object -First 1 | Copy-Item -Destination $target -Force
    }
    Remove-Item $temp -Recurse -Force
}

try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Bassislager braucht ein 64-Bit-Windows.' }
    foreach ($dll in 'msvcp140.dll', 'vcruntime140_1.dll') {
        if (-not (Test-Path (Join-Path $env:SystemRoot "System32\$dll"))) {
            throw "Es fehlt die Microsoft-Laufzeitbibliothek. Bitte installieren und nochmal starten: https://aka.ms/vs/17/release/vc_redist.x64.exe"
        }
    }
    New-Item -ItemType Directory -Force -Path $tools | Out-Null
    if (-not (Test-Path (Join-Path $tools 'uv\uv.exe'))) {
        Write-Host 'uv wird geladen ...'
        $env:UV_UNMANAGED_INSTALL = Join-Path $tools 'uv'
        Invoke-RestMethod 'https://astral.sh/uv/install.ps1' | Invoke-Expression
        if (-not (Test-Path (Join-Path $tools 'uv\uv.exe'))) { throw 'uv liess sich nicht installieren.' }
    }
    Get-Tool 'ffmpeg' 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip' `
        'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' @('ffmpeg.exe', 'ffprobe.exe')
    $deno = 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip'
    Get-Tool 'deno' $deno "$deno.sha256sum" @('deno.exe')
} catch {
    Write-Host "Fehler: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
