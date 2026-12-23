@echo off
setlocal
cd /d "%~dp0"
echo === GitHub Analytics - instalacao ===

set "PY="
where py >nul 2>&1
if %errorlevel%==0 set "PY=py -3"
if not defined PY (
  where python >nul 2>&1
  if %errorlevel%==0 set "PY=python"
)
if not defined PY (
  echo Python nao encontrado. Instale o Python 3.11 ou superior em https://www.python.org/downloads/
  echo Marque a opcao "Add python.exe to PATH" no instalador.
  pause
  exit /b 1
)

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
  echo E necessario Python 3.11 ou superior. Versao encontrada:
  %PY% --version
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Falha ao criar o ambiente virtual.
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Falha ao instalar as dependencias.
  pause
  exit /b 1
)

if not exist "data" mkdir data
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Arquivo .env criado a partir do .env.example.
)

echo.
echo Instalacao concluida. Execute run.bat para iniciar em http://localhost:5551
pause
