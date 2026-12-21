@echo off
rem Prepara o Oraculo neste PC. Pode rodar de novo.
chcp 65001 >nul
cd /d "%~dp0"

rem Uma .venv copiada de outro PC nao funciona: se falhar, e refeita.
.venv\Scripts\python.exe -c "" >nul 2>&1
if not errorlevel 1 goto bibliotecas
echo Criando a pasta .venv...
python -m venv --clear .venv
if errorlevel 1 goto sem_python

:bibliotecas
echo Instalando as bibliotecas...
.venv\Scripts\python.exe -m pip install --quiet -r requirements.txt
if errorlevel 1 goto sem_bibliotecas
.venv\Scripts\python.exe -m scripts.instalar
goto fim

:sem_python
echo Nao deu para criar a .venv. Instale o Python em https://www.python.org/downloads/
echo marcando "Add python.exe to PATH" e rode de novo.
goto fim

:sem_bibliotecas
echo Nao deu para instalar as bibliotecas. Confira a internet e rode de novo.

:fim
pause
