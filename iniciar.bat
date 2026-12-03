@echo off
REM Inicia o Sistema de Análise de Matrículas (Windows)
cd /d "%~dp0"
if not exist .venv (
  echo Criando ambiente Python...
  python -m venv .venv || goto erro
  .venv\Scripts\python -m pip install -r requirements.txt || goto erro
)
.venv\Scripts\python -m app
goto fim
:erro
echo Falha na instalacao. Verifique se o Python 3.11+ esta instalado.
pause
:fim
