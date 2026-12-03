@echo off
setlocal
cd /d "%~dp0"

set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
    echo Nu gasesc mediul virtual .venv.
    echo Verifica daca ai instalat bibliotecile in folderul proiectului.
    pause
    exit /b 1
)

rem Porneste interfata grafica fara fereastra cmd.
start "" "%PYTHONW%" "%~dp0gui.py"