"""A sessao de quem administra: outro cookie, que o navegador so manda para /api/admin.

Nao serve para o chat, e a sessao do chat nao serve aqui. Acaba em 2 horas sem uso.
"""

import secrets
import time
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from app.api.sessoes import gravar_cookie
from app.nucleo import administradores

COOKIE = "oraculo_admin"
CAMINHO = "/api/admin"
SEM_USO = 2 * 3600  # segundos
VALIDADE = 12 * 3600  # mesmo em uso

ABERTAS = {}  # valor do cookie -> SessaoDoAdministrador


class SessaoDoAdministrador:
    def __init__(self, email, senha_hash):
        self.email = email
        self.senha_hash = senha_hash  # se a senha mudar, a sessao deixa de valer
        self.aberta = self.usada = time.time()

    def vale(self):
        agora = time.time()
        return (agora - self.usada < SEM_USO and agora - self.aberta < VALIDADE
                and administradores.hash_guardado(self.email) == self.senha_hash)


def abrir(pedido: Request, resposta: Response, email, senha_hash):
    token = secrets.token_urlsafe(32)
    ABERTAS[token] = SessaoDoAdministrador(email, senha_hash)
    gravar_cookie(pedido, resposta, COOKIE, token, VALIDADE, CAMINHO)


def encerrar(pedido: Request, resposta: Response):
    ABERTAS.pop(pedido.cookies.get(COOKIE), None)
    gravar_cookie(pedido, resposta, COOKIE, "", 0, CAMINHO)


def sessao_aberta(pedido: Request):
    """A sessao do administrador que entrou, ou None."""
    token = pedido.cookies.get(COOKIE)
    sessao = ABERTAS.get(token)
    if sessao and sessao.vale():
        sessao.usada = time.time()
        return sessao
    ABERTAS.pop(token, None)
    return None


TalvezAdministrador = Annotated[SessaoDoAdministrador | None, Depends(sessao_aberta)]


def exigir_administrador(sessao: TalvezAdministrador):
    if not sessao:
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Entre como administrador para continuar.")
    return sessao


AdministradorAtual = Annotated[SessaoDoAdministrador, Depends(exigir_administrador)]
