@echo off
rem qa-engine: botao "explorar tela". Mapa da tela (elementos, links, APIs) e colecao do Postman.
cd /d "%~dp0.."
set /p TELA=Tela (nome em explorar.telas do qa.config.yaml): 
set /p PERFIL=Perfil (Enter = o primeiro): 
if "%PERFIL%"=="" (
  ".venv\Scripts\qa.exe" explorar %TELA%
) else (
  ".venv\Scripts\qa.exe" explorar %TELA% --perfil %PERFIL%
)
echo.
pause
