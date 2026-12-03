@echo off
rem qa-engine: botao "setup". Duplo clique ou rode no terminal.
cd /d "%~dp0.."

".venv\Scripts\qa.exe" setup
echo.
pause
