"""O que a tela faz antes de mandar uma senha (src/selo.js), para os testes falarem com o servidor como ela."""

import secrets

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.api import selo

SECRETOS = ("senha", "atual", "nova", "convite", "token")


def selar(senha):
    dados = selo.chave_da_vez()
    minha = ec.generate_private_key(ec.SECP256R1())
    dele = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), selo._em_bytes(dados["chave"]))
    chave = HKDF(SHA256(), 32, None, selo.USO).derive(minha.exchange(ec.ECDH(), dele))
    numero = secrets.token_bytes(12)
    cifra = AESGCM(chave).encrypt(numero, senha.encode(), dados["prazo"].encode())
    publica = minha.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return ".".join((dados["prazo"], *map(selo._em_texto, (publica, numero, cifra))))


def corpo_selado(corpo):
    return {nome: selar(valor) if nome in SECRETOS and valor else valor for nome, valor in corpo.items()}
