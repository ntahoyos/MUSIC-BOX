$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
# Prefiere Python 3.12 (la versión más estable con Kivy 2.3.x); si no existe usa la predeterminada.
$ver = '-3.12'
py $ver --version 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { $ver = '-3' }
if (-not (Test-Path '.venv\Scripts\python.exe')) { py $ver -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Falló la instalación de dependencias.' }
& .\.venv\Scripts\python.exe main.py
if ($LASTEXITCODE -ne 0) { throw 'Music Box terminó con un error.' }
