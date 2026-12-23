@echo off
rem Chat pela web. Deixe esta janela aberta enquanto as pessoas usam.
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python.exe -m app.api
if errorlevel 1 pause
