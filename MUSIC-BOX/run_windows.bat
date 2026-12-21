@echo off
cd /d "%~dp0"
REM Prefiere Python 3.12 (la version mas estable con Kivy 2.3.x); si no existe usa la predeterminada.
set PYV=-3.12
py %PYV% --version >nul 2>&1
if errorlevel 1 set PYV=-3
if not exist .venv\Scripts\python.exe (
  py %PYV% -m venv .venv
  if errorlevel 1 goto error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 goto error
python main.py
if errorlevel 1 goto error
exit /b 0
:error
echo.
echo Music Box no pudo iniciarse. Revisa el mensaje anterior.
pause
