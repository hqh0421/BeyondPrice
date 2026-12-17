[CmdletBinding()]
param(
 [ValidateRange(0,65535)][int]$Port=8765,
 [string]$Database,
 [string]$LogDirectory,
 [switch]$NoOperationalLogs
)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$prev=$env:PYTHONPATH
Push-Location -LiteralPath $repo
try {
 $env:PYTHONPATH=Join-Path $repo 'app'
 $options=@('-B','-m','beyondprice.server','--port',"$Port")
 if($Database){ $options += @('--db',$Database) }
 if($LogDirectory){ $options += @('--log-dir',$LogDirectory) }
 if($NoOperationalLogs){ $options += '--no-operational-logs' }
 & python @options
 $code=$LASTEXITCODE
} finally {
 $env:PYTHONPATH=$prev
 Pop-Location
}
exit $code
