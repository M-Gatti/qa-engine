@echo off
rem qa-engine: botao "evidencias". Duplo clique ou rode no terminal.
cd /d "%~dp0.."
set /p PBI=PBI: 
".venv\Scripts\qa.exe" evidencias %PBI%
echo.
pause
