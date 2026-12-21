@echo off
rem Tira o modelo da memoria e desliga o PostgreSQL.
chcp 65001 >nul
cd /d "%~dp0"

"%LOCALAPPDATA%\Programs\Ollama\ollama.exe" stop nemotron-3.5-bolt:e4b
postgres\pgsql\bin\pg_ctl.exe -D dados\pg stop
echo.
echo Para fechar o Ollama: clique com o botao direito no icone dele e em Quit Ollama.
pause
