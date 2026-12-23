@echo off
rem Abre o chat. O proprio programa liga o banco e o Ollama, se precisar.
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python.exe -m app.terminal
if errorlevel 1 pause
