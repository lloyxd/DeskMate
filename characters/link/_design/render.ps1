# Re-export the character sheets from the composed HTML.
# Edit the vector sources, run build_sheets.py, then run this script.
$ErrorActionPreference = "Stop"
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$design = Split-Path -Parent $MyInvocation.MyCommand.Path
$out = Split-Path -Parent $design

function Export-Sheet($htmlName, $pngName, $width, $height) {
    $html = Join-Path $design $htmlName
    $png = Join-Path $out $pngName
    $url = "file:///" + ($html -replace "\\", "/")
    & $edge --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 `
        "--window-size=$width,$height" "--screenshot=$png" $url
    if (-not (Test-Path $png)) { throw "Missing $png" }
    $item = Get-Item $png
    Write-Output "$png  $($item.Length) bytes"
}

Export-Sheet "turnaround.html" "link_full_display.png" 3200 1520
Export-Sheet "poses.html" "link_side_panel.png" 3200 1920
