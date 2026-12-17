[CmdletBinding()]
param(
 [ValidateRange(0,65535)][int]$Port=8765,
 [string]$Database
)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$prev=$env:PYTHONPATH
Push-Location -LiteralPath $repo
try {
 $env:PYTHONPATH=Join-Path $repo 'app'
 if($Database){ & python -B -m beyondprice.server --port $Port --db $Database }
 else { & python -B -m beyondprice.server --port $Port }
 $code=$LASTEXITCODE
} finally {
 $env:PYTHONPATH=$prev
 Pop-Location
}
exit $code
