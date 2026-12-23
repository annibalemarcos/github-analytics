@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Ambiente nao encontrado. Executando install.bat...
  call install.bat
)

call ".venv\Scripts\activate.bat"
echo Iniciando GitHub Analytics em http://localhost:5551  (Ctrl+C para parar)
python app.py
pause
