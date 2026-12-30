# Legt die Verknuepfung "Bassislager" mit Symbol auf den Desktop. Aufruf aus der Oberflaeche (bassislager/shortcut.py).
# Nur ASCII, wie setup.ps1.
$ErrorActionPreference = 'Stop'
try {
    $root = Split-Path -Parent $PSScriptRoot
    $icon = Join-Path $PSScriptRoot 'bassislager.ico'
    if ($root.StartsWith('\\')) {   # Symbole von Netzwerkpfaden (WSL) zeigt Windows oft nicht an
        $folder = Join-Path $env:LOCALAPPDATA 'Bassislager'
        New-Item -ItemType Directory -Force -Path $folder | Out-Null
        Copy-Item $icon $folder -Force
        $icon = Join-Path $folder 'bassislager.ico'
    }
    $file = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Bassislager.lnk'
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($file)
    $link.TargetPath = Join-Path $root 'start.bat'
    $link.WorkingDirectory = $env:USERPROFILE
    $link.IconLocation = "$icon,0"
    $link.Save()
    Unblock-File $file   # als "aus dem Internet" markiert, verliert sie ihr Symbol
} catch {
    Write-Host $_.Exception.Message
    exit 1
}
