"""Liga o PostgreSQL e o Ollama quando estao desligados."""

import os
import subprocess
import time
from pathlib import Path

from app import config
from app.nucleo import modelo

APLICATIVO_OLLAMA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama app.exe"
ESPERA_DO_OLLAMA = 30  # segundos
# processo em "janela" escondida: o Ctrl+C do chat nao derruba o banco
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _pg_ctl(*argumentos):
    return subprocess.run(
        [config.PG_BIN / "pg_ctl", "-D", config.PG_CLUSTER, *argumentos],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=SEM_JANELA,
    ).returncode


def banco_ligado():
    return _pg_ctl("status") == 0


def ligar_banco():
    log = config.RAIZ / "dados" / "pg.log"
    if _pg_ctl("-l", log, "-w", "start") != 0:
        raise OSError(f"o PostgreSQL não ligou; veja {log}")


def ollama_ligado():
    try:
        modelo.esta_carregado()
    except modelo.ErroModelo:
        return False
    return True


def ligar_ollama():
    os.startfile(APLICATIVO_OLLAMA)  # como dar dois cliques no programa
    limite = time.time() + ESPERA_DO_OLLAMA
    while not ollama_ligado():
        if time.time() > limite:
            raise OSError("o Ollama não respondeu")
        time.sleep(1)


def ligar(avisar):
    """Liga o que estiver desligado. "avisar(titulo, chamada)" antes de cada etapa."""
    if not banco_ligado():
        avisar("Ligando o banco de dados", "ligar_banco()")
        ligar_banco()
    if not ollama_ligado():
        avisar("Abrindo o Ollama", "ligar_ollama()")
        ligar_ollama()
