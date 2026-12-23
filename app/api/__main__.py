"""Liga o servidor web. Para rodar: web.bat

Escuta so neste computador (127.0.0.1); quem leva para fora e o tunel.
"""

import socket

import uvicorn

from app import config
from app.api import aplicacao
from app.nucleo import servicos

ENDERECO = "127.0.0.1"
# o tunel reaproveita conexoes paradas; com os 5 s do padrao, ele usava uma ja fechada
CONEXAO_PARADA = 120  # segundos
ESPERA_AO_FECHAR = 3  # segundos para terminar as respostas em andamento


def conferir_tela():
    if not (config.PASTA_DA_TELA / "index.html").exists():
        raise SystemExit(f"A tela ainda não foi montada. Em {config.PROJETO_DA_TELA}, rode:\n"
                         "  npm install\n  npm run build")


def conferir_porta():
    with socket.socket() as teste:
        try:
            teste.bind((ENDERECO, config.PORTA_WEB))
        except OSError as erro:
            raise SystemExit(f"A porta {config.PORTA_WEB} está ocupada ({erro}). Feche o outro "
                             "servidor ou mude PORTA_WEB em app/config.py.") from erro


def ligar_servicos():
    try:
        servicos.ligar(lambda titulo, _: print(f"{titulo}..."))
    except OSError as erro:  # a tela abre mesmo assim e explica o que falta
        print(f"Não consegui ligar tudo: {erro}")


def main():
    conferir_tela()
    conferir_porta()
    ligar_servicos()
    print(f"Oráculo na web: http://localhost:{config.PORTA_WEB}  (Ctrl+C para parar)")
    print("Crie quem pode entrar com: usuarios.bat criar EMAIL")
    uvicorn.run(aplicacao.criar(), host=ENDERECO, port=config.PORTA_WEB, log_level="warning",
                server_header=False, timeout_keep_alive=CONEXAO_PARADA,
                timeout_graceful_shutdown=ESPERA_AO_FECHAR)


if __name__ == "__main__":
    main()
