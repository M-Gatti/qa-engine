@echo off
rem qa-engine: botao "executar". Duplo clique ou rode no terminal.
cd /d "%~dp0.."
set /p PBI=PBI: 
".venv\Scripts\qa.exe" rodar %PBI%
echo.
pause
