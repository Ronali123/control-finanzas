@echo off
rem Inicia Control de Finanzas y lo abre en el navegador. Cierra esta ventana para detener el servidor.
cd /d "%~dp0"
title Control de Finanzas

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual e instalando dependencias, solo la primera vez...
    python -m venv .venv || goto :error
    ".venv\Scripts\pip" install -r requirements.txt || goto :error
)

if not exist "data\finanzas.db" (
    echo Base vacia: cargando datos de ejemplo...
    ".venv\Scripts\python" seed.py
)

if "%PORT%"=="" set PORT=5000
start "" "http://127.0.0.1:%PORT%"
echo Servidor en http://127.0.0.1:%PORT%  (Ctrl+C o cerrar la ventana para detener)
".venv\Scripts\python" run.py
goto :eof

:error
echo.
echo No se pudo preparar el entorno. Revisa que Python 3.11+ este instalado.
pause
