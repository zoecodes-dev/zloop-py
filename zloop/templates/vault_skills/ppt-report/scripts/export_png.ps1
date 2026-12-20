# Export each slide of a .pptx to PNG (requires PowerPoint COM)
# Usage: powershell -File export_png.ps1 -Pptx <path> -OutDir <dir> [-Width 1600]
#
# IMPORTANT: do NOT Quit PowerPoint if it was already running.
#   New-Object -ComObject attaches to the RUNNING instance instead of starting
#   a new one. Calling Quit() then closes the user's open documents without
#   saving. (Real incident 2026-08-26: an in-progress deck was lost this way.)
#
# ASCII only on purpose: Windows PowerShell 5.1 mis-parses non-ASCII .ps1
# files depending on BOM/codepage. Keep comments in English here.
param(
    [Parameter(Mandatory=$true)][string]$Pptx,
    [Parameter(Mandatory=$true)][string]$OutDir,
    [int]$Width = 1600
)
$ErrorActionPreference = "Stop"
$Pptx = (Resolve-Path $Pptx).Path
New-Item -ItemType Directory -Force $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path
$Height = [int]($Width * 9 / 16)

$wasRunning = [bool](Get-Process POWERPNT -ErrorAction SilentlyContinue)
if ($wasRunning) {
    Write-Output "[note] PowerPoint already running - attaching, will NOT quit it"
}

$pp = New-Object -ComObject PowerPoint.Application
$pres = $null
try {
    # msoFalse=0 : open without a window
    $pres = $pp.Presentations.Open($Pptx, $true, $true, $false)
    $i = 1
    foreach ($slide in $pres.Slides) {
        $name = "{0:d2}" -f $i
        $slide.Export("$OutDir\slide-$name.png", "PNG", $Width, $Height)
        $i++
    }
    Write-Output "exported $($i-1) slides -> $OutDir"
} finally {
    if ($pres -ne $null) {
        try { $pres.Close() } catch { }
    }
    if (-not $wasRunning) {
        try { $pp.Quit() | Out-Null } catch { }
    }
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($pp) | Out-Null
}
