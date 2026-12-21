"""Prepara o Oraculo neste PC: modelo, banco e o comando "oraculo".

Quem chama e o instalar.bat, depois de montar a .venv. Pode rodar de novo.
"""

import os
import subprocess
from pathlib import Path

import psycopg

from app import config, modelo, servicos
from scripts import preparar_banco, preparar_memoria

OLLAMA = servicos.APLICATIVO_OLLAMA.with_name("ollama.exe")
ATALHO = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/oraculo.cmd"


def listar_faltas():
    """O que o instalador nao baixa sozinho e ainda nao esta no lugar."""
    exigidos = (
        (OLLAMA, "instale o Ollama: https://ollama.com/download"),
        (config.PG_BIN / "pg_ctl.exe",
         f"extraia o PostgreSQL 15 portátil (zip da EDB) em {config.PG_BIN.parent}"),
        (preparar_banco.DUMP, f"copie o dump do banco para {preparar_banco.DUMP}"),
    )
    return [como_resolver for arquivo, como_resolver in exigidos if not arquivo.exists()]


def baixar_modelo():
    if not servicos.ollama_ligado():
        servicos.ligar_ollama()
    consulta = subprocess.run([OLLAMA, "show", modelo.MODELO], capture_output=True)
    if consulta.returncode != 0:
        print(f"Baixando o modelo {modelo.MODELO} (são vários GB)...", flush=True)
        subprocess.run([OLLAMA, "pull", modelo.MODELO], check=True)


def criar_atalho():
    """Cria o comando "oraculo" numa pasta que o Windows ja procura (PATH)."""
    # o chcp vem antes do caminho para pastas com acento funcionarem
    ATALHO.write_text(
        "@echo off\nsetlocal\nchcp 65001 >nul\n"
        f'call "{config.RAIZ / "iniciar.bat"}"\n',
        encoding="utf-8",
    )


def main():
    faltas = listar_faltas()
    if faltas:
        raise SystemExit("Falta:\n- " + "\n- ".join(faltas)
                         + "\nDepois rode o instalar.bat de novo.")
    try:
        baixar_modelo()
        preparar_banco.main()
        preparar_memoria.main()
        criar_atalho()
    except (OSError, subprocess.CalledProcessError, psycopg.Error) as erro:
        raise SystemExit(f"A instalação parou: {erro}\n"
                         "Corrija e rode o instalar.bat de novo.")
    print('Pronto. Abra o terminal e digite "oraculo".')


if __name__ == "__main__":
    main()
