# Ejecutar desde PowerShell después de instalar requirements y descargar Redis portátil.
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDir
$pythonExe = Join-Path $projectDir '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Crear primero .venv e instalar requirements.' }
& $pythonExe scripts/init_env.py
New-Item -ItemType Directory -Force -Path '.cache','storage/redis' | Out-Null
$redisExe = Join-Path $projectDir '.cache/redis/Redis-8.12.2-Windows-x64-msys2/redis-server.exe'
if (-not (Test-Path -LiteralPath $redisExe)) { throw 'Descargar Redis con scripts/setup_redis_windows.ps1.' }
$redisConfig = @'
bind 127.0.0.1
port 6387
protected-mode yes
dir storage/redis
appendonly yes
appendfsync always
save ""
maxmemory 256mb
maxmemory-policy noeviction
'@
$redisConfig | Set-Content -LiteralPath '.cache/redis-local.conf' -Encoding utf8NoBOM
if (-not (Get-NetTCPConnection -State Listen -LocalPort 6387 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $redisExe -ArgumentList '.cache/redis-local.conf' -WorkingDirectory $projectDir -WindowStyle Hidden -RedirectStandardOutput '.cache/redis.stdout.log' -RedirectStandardError '.cache/redis.stderr.log'
}
$env:PYTHONUTF8 = '1'
$env:PHOENIX_HOST = '127.0.0.1'
$env:PHOENIX_WORKING_DIR = Join-Path $projectDir 'storage/phoenix'
$env:PHOENIX_ALLOW_EXTERNAL_RESOURCES = 'false'
$env:PHOENIX_TELEMETRY_ENABLED = 'false'
$env:PHOENIX_DISABLE_AGENT_ASSISTANT = 'true'
$env:PHOENIX_ENABLE_MCP_SERVER = 'false'
$env:PHOENIX_ALLOWED_SANDBOX_PROVIDERS = 'NONE'
if (-not (Get-NetTCPConnection -State Listen -LocalPort 6006 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $pythonExe -ArgumentList @('-m','phoenix.server.main','serve','--port','6006') -WorkingDirectory $projectDir -WindowStyle Hidden -RedirectStandardOutput '.cache/phoenix.stdout.log' -RedirectStandardError '.cache/phoenix.stderr.log'
}
if (-not (Get-NetTCPConnection -State Listen -LocalPort 8077 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $pythonExe -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8077','--no-access-log') -WorkingDirectory $projectDir -WindowStyle Hidden -RedirectStandardOutput '.cache/api.stdout.log' -RedirectStandardError '.cache/api.stderr.log'
}
Write-Output 'Servicios iniciados. Esperar /health y Phoenix. Iniciar el worker en otra terminal:'
Write-Output '.\.venv\Scripts\python.exe -m app.worker'
