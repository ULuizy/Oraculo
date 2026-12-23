@echo off
rem Tira o modelo da memoria e desliga o PostgreSQL.
chcp 65001 >nul
cd /d "%~dp0"

rem o nome do modelo vem de app\nucleo\modelo.py, para nao precisar mudar em dois lugares
for /f %%m in ('.venv\Scripts\python.exe -c "from app.nucleo import modelo; print(modelo.MODELO)"') do "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" stop %%m
postgres\pgsql\bin\pg_ctl.exe -D dados\pg stop
echo.
echo Para fechar o Ollama: clique com o botao direito no icone dele e em Quit Ollama.
pause
