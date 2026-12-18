# Port comunitario para la demo local. En contenedores se utiliza la imagen oficial de Redis.
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$cacheDir = Join-Path $projectDir '.cache'
New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null
$archive = Join-Path $cacheDir 'redis.zip'
Invoke-WebRequest -Uri 'https://github.com/redis-windows/redis-windows/releases/download/8.12.2/Redis-8.12.2-Windows-x64-msys2.zip' -OutFile $archive
$expectedHash = '885BBE7C561448D65B7330A74B173A215A9003EF6299EAF765D6E0F9F775C16A'
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expectedHash) { throw 'SHA-256 incorrecto.' }
Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $cacheDir 'redis') -Force
Write-Output 'Redis portátil preparado dentro de .cache; no se instaló ningún servicio de Windows.'
