"""A senha sai do navegador ja cifrada, num token que serve uma vez so.

O HTTPS cifra o caminho, mas quem o abre no meio (o servico do tunel) e a aba Rede do navegador veriam a
senha. Entao a tela pede GET /api/chave, combina com a chave deste servidor um segredo novo (ECDH P-256 +
HKDF) e manda cada senha cifrada (AES-GCM). Aqui ela e aberta antes de chegar as rotas, que nem sabem disso.
Senha em texto puro e recusada: nao ha volta para o jeito antigo.

Token: prazo.conferencia.chave_do_navegador.numero.cifra, em base64 para endereco. O outro lado: src/selo.js.
"""

import base64
import binascii
import hashlib
import hmac
import secrets
import threading
import time
from typing import Annotated

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import BeforeValidator, Field
from pydantic_core import PydanticCustomError

VALIDADE = 120  # segundos entre pedir a chave e usar
MAXIMO_DO_TOKEN = 4000  # caracteres
USO = b"oraculo senha v1"
RECUSADO = "selo_recusado"
AVISO = "Não consegui ler a senha com segurança. Recarregue a página e tente de novo."

# nascem com o servidor e nunca saem da memoria: uma conversa gravada hoje nao abre depois que ele reinicia
_CHAVE = ec.generate_private_key(ec.SECP256R1())
_SEGREDO_DO_PRAZO = secrets.token_bytes(32)
_usados = {}  # chave do navegador -> ate quando lembrar dela
_USANDO = threading.Lock()


def _em_texto(dados):
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def _em_bytes(texto):
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _conferencia(prazo):
    return _em_texto(hmac.digest(_SEGREDO_DO_PRAZO, prazo.encode(), hashlib.sha256))


def chave_da_vez():
    """O que o navegador precisa para cifrar. Nada aqui e segredo."""
    prazo = str(int(time.time()) + VALIDADE)
    publica = _CHAVE.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return {"chave": _em_texto(publica), "prazo": f"{prazo}.{_conferencia(prazo)}"}


def _usar_uma_vez(chave_do_navegador, prazo):
    with _USANDO:
        agora = time.time()
        for antiga in [chave for chave, ate in _usados.items() if ate < agora]:
            del _usados[antiga]
        if chave_do_navegador in _usados:
            raise ValueError("token repetido")
        _usados[chave_do_navegador] = prazo


def _abrir(token):
    if len(token) > MAXIMO_DO_TOKEN:
        raise ValueError("token grande demais")
    prazo, conferencia, navegador, numero, cifra = token.split(".")
    if not hmac.compare_digest(conferencia.encode(), _conferencia(prazo).encode()) or int(prazo) < time.time():
        raise ValueError("token vencido")
    ponto = _em_bytes(navegador)
    combinado = _CHAVE.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ponto))
    chave = HKDF(SHA256(), 32, None, USO).derive(combinado)
    senha = AESGCM(chave).decrypt(_em_bytes(numero), _em_bytes(cifra), f"{prazo}.{conferencia}".encode()).decode()
    _usar_uma_vez(ponto, int(prazo))
    return senha


def abrir(token):
    """A senha que veio no token; vazio continua vazio. O motivo da recusa nunca leva a senha nem o token."""
    if token == "":
        return ""
    try:
        return _abrir(token)
    except (ValueError, TypeError, AttributeError, binascii.Error, InvalidTag):
        raise PydanticCustomError(RECUSADO, AVISO) from None


Selada = Annotated[str, BeforeValidator(abrir), Field(repr=False)]
