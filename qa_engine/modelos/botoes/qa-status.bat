@echo off
rem qa-engine: botao "status". Duplo clique ou rode no terminal.
cd /d "%~dp0.."
set /p PBI=PBI: 
".venv\Scripts\qa.exe" status %PBI%
echo.
pause
