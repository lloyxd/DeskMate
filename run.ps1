Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$exe = Join-Path $PSScriptRoot "target\release\linkclick.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
        $cargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
        if (Test-Path -LiteralPath $cargoBin) {
            $env:PATH = "$cargoBin;$env:PATH"
        }
    }
    cargo build --release
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ($args.Count -eq 0) {
    & $exe --character totoro_cel
} else {
    & $exe @args
}
exit $LASTEXITCODE
