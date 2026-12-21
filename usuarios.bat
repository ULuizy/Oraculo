@echo off
rem usuarios.bat criar NOME / remover NOME / listar / permitir administrador NOME
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python.exe -m scripts.usuarios %*
