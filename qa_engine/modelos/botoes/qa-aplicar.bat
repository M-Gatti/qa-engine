@echo off
rem qa-engine: botao "aplicar". Duplo clique ou rode no terminal.
cd /d "%~dp0.."
set /p PBI=PBI: 
set /p HASH=Hash aprovado: 
".venv\Scripts\qa.exe" aplicar %PBI% --hash %HASH%
echo.
pause
