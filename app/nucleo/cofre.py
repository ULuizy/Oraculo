"""Guarda segredos cifrados (hoje, a senha do banco de cada empresa).

A chave fica no .env e o texto cifrado, no banco "oraculo": quem levar so um dos dois nao le nada.
Quem controla o servidor tem os dois. O "dono" entra na conta: o segredo de uma empresa, copiado
para o lugar de outra, nao abre.
"""

import base64
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app import config
from app.nucleo.conectores import ErroDeConexao

CHAVE = "CHAVE_DO_COFRE"  # nome da variavel no .env
TAMANHO_DO_NUMERO = 12  # bytes sorteados a cada vez, que o AES-GCM pede


def _cifra():
    texto = config.ler_env().get(CHAVE, "")
    if not texto:
        raise ErroDeConexao("Falta a chave do cofre no servidor. Quem cuida dele precisa rodar o instalar.bat.")
    return AESGCM(base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4)))


def fechar(segredo, dono):
    numero = secrets.token_bytes(TAMANHO_DO_NUMERO)
    return base64.b64encode(numero + _cifra().encrypt(numero, segredo.encode(), dono.encode())).decode()


def abrir(guardado, dono):
    dados = base64.b64decode(guardado)
    try:
        return _cifra().decrypt(dados[:TAMANHO_DO_NUMERO], dados[TAMANHO_DO_NUMERO:], dono.encode()).decode()
    except InvalidTag:
        raise ErroDeConexao("Não consegui abrir a senha guardada do banco. Conecte o banco de novo.") from None
