@echo off
REM Double-click to open the clip review editor (starts the local server and the browser).
cd /d "%~dp0"
set PY=py
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
echo Editor de revision: deja esta ventana abierta mientras trabajas. Ctrl+C para cerrar.
%PY% review.py %*
pause
