@echo off
rem sem nada depois, mostra tudo o que ele faz
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python.exe -m scripts.usuarios %*
