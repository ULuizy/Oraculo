"""Liga o Conector de verdade (pasta conector/) dentro do teste, com HTTPS, no papel do servidor da empresa."""

import os
import ssl
import sys
import threading
from unittest import mock

import certifi

from app import config
from app.nucleo.conectores import rede
from testes import postgres_temporario

sys.path.insert(0, str(config.RAIZ / "conector"))  # ele roda sozinho, fora do Oraculo
import bancos  # noqa: E402, F401
import conector as programa  # noqa: E402

CHAVE = "k" * 43


def com_https(classe, servidor):
    """Poe HTTPS na frente e devolve a porta. O certificado e o de teste, o mesmo do PostgreSQL temporario."""
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(config.PG_CLUSTER / "server.crt", config.PG_CLUSTER / "server.key")
    servidor.socket = contexto.wrap_socket(servidor.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    classe.addClassCleanup(servidor.server_close)
    classe.addClassCleanup(servidor.shutdown)
    return servidor.server_address[1]


def ligar(classe, **ajustes):
    """(porta, registro). Chame depois de postgres_temporario.usar; os ajustes sao os do .env dele."""
    registro = []
    autoridade = rede.autoridades(postgres_temporario.certificado())  # no lugar das publicas
    for troca in (mock.patch.dict(os.environ, {"BANCO_HOST": config.ESTE_PC, **ajustes}), mock.patch.object(certifi, "where", lambda: autoridade),
                  mock.patch.object(programa, "registrar", registro.append)):
        troca.start()
        classe.addClassCleanup(troca.stop)
    return com_https(classe, programa.criar_servidor(config.ESTE_PC, 0, CHAVE)), registro
