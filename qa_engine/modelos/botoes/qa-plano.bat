@echo off
rem qa-engine: botao "plano". Duplo clique ou rode no terminal.
cd /d "%~dp0.."
set /p PBI=PBI: 
set /p TASK=ID da Task de QA: 
".venv\Scripts\qa.exe" plano %PBI% --task %TASK%
echo.
pause
