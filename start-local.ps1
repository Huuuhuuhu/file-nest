param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { throw '请先按 README 安装 Python 依赖。' }
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'dist\index.html'))) { throw '请先运行 npm.cmd ci 和 npm.cmd run build。' }
Write-Host "File Nest: http://127.0.0.1:$Port"
& $taskPython -m file_nest --port $Port
