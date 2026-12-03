@echo off
rem qa-engine: botao "login". Duplo clique ou rode no terminal.
cd /d "%~dp0.."

".venv\Scripts\qa.exe" login
echo.
pause
