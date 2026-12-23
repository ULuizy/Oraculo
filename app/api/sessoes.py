"""Quem esta conversando: o cookie, as sessoes abertas e o bloqueio por senha errada.

Tudo fica na memoria do servidor: reiniciar pede login de novo, e so pode haver um processo.
"""

import secrets
import threading
import time
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from app.nucleo import armazem, permissoes, usuarios

COOKIE = "oraculo_sessao"
VALIDADE_DA_SESSAO = 12 * 3600  # segundos
ESPERA_APOS_SENHA_ERRADA = 1
MAXIMO_DE_SENHAS_ERRADAS = 5  # seguidas, no mesmo usuario
BLOQUEIO_DE_LOGIN = 300  # segundos
SAUDACAO = "Oi{}! Eu sou o Oráculo. O que você quer descobrir hoje?"

SESSOES = {}  # valor do cookie -> Sessao
SENHAS_ERRADAS = {}  # usuario -> horarios dos erros recentes
_CONTANDO = threading.Lock()


class Sessao:
    def __init__(self, usuario, senha_hash, apelido=None):
        self.usuario = usuario  # o e-mail (ou o nome, nas contas antigas)
        self.senha_hash = senha_hash  # se a senha mudar, a sessao deixa de valer
        self.expira = time.time() + VALIDADE_DA_SESSAO
        self.apelido = apelido
        self.senha_provisoria = None  # {"por", "quando"}: gerada pelo gestor, falta a pessoa criar a dela
        self.saudacao = SAUDACAO.format(f", {apelido}" if apelido else "")
        self.recomecar()

    def recomecar(self):
        # a saudacao no historico faz o modelo saber com quem fala
        self.historico = [{"role": "assistant", "content": self.saudacao}]

    def acompanhar(self, campo, mudanca):
        """A pessoa mudou a propria conta: esta sessao continua valendo."""
        self.usuario = mudanca.conta
        self.apelido = mudanca.valor if campo == "nome" else self.apelido

    def pode(self, ferramenta):
        with armazem.como(self.usuario):
            return permissoes.pode(ferramenta)

    def para_a_tela(self):
        return {"usuario": self.usuario, "nome": self.apelido or self.usuario,
                "saudacao": self.saudacao,
                "administrador": self.pode(permissoes.MUDAR_USUARIOS),
                "gestor": self.pode(permissoes.GERIR_EMPRESA),
                "senha_provisoria": self.senha_provisoria}


def _gravar_cookie(pedido, resposta, valor, validade):
    resposta.set_cookie(
        COOKIE, valor, max_age=validade, httponly=True, samesite="strict",
        secure=pedido.headers.get("X-Forwarded-Proto") == "https",  # pelo tunel
    )


def abrir(pedido: Request, resposta: Response, nome, senha_hash):
    token = secrets.token_urlsafe(32)
    sessao = Sessao(nome, senha_hash, usuarios.apelido(nome))
    sessao.senha_provisoria = usuarios.senha_provisoria(nome)
    SESSOES[token] = sessao
    _gravar_cookie(pedido, resposta, token, VALIDADE_DA_SESSAO)
    return sessao


def encerrar(pedido: Request, resposta: Response):
    SESSOES.pop(pedido.cookies.get(COOKIE), None)
    _gravar_cookie(pedido, resposta, "", 0)


def encerrar_todas_de(usuario):
    for token, sessao in list(SESSOES.items()):
        if sessao.usuario == usuario:
            SESSOES.pop(token, None)


def recomecar_conversas_de(usuarios_):
    """O que a pessoa ve mudou: o que foi lido antes nao pode continuar na conversa."""
    for sessao in list(SESSOES.values()):
        if sessao.usuario in usuarios_:
            sessao.recomecar()


def usuarios_com_sessao():
    agora = time.time()
    return sorted({s.usuario for s in list(SESSOES.values()) if s.expira > agora})


def sessao_aberta(pedido: Request):
    """A sessao de quem entrou, ou None."""
    token = pedido.cookies.get(COOKIE)
    sessao = SESSOES.get(token)
    if (sessao and sessao.expira > time.time()
            and usuarios.hash_guardado(sessao.usuario) == sessao.senha_hash):
        return sessao
    SESSOES.pop(token, None)
    return None


def exigir_sessao(sessao: Annotated[Sessao | None, Depends(sessao_aberta)]):
    if not sessao:
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Entre para continuar.")
    return sessao


# so para trocar a senha: aceita quem ainda esta com a senha provisoria
SessaoDeQuemEntrou = Annotated[Sessao, Depends(exigir_sessao)]


def exigir_senha_propria(sessao: SessaoDeQuemEntrou):
    if sessao.senha_provisoria:
        raise HTTPException(HTTPStatus.FORBIDDEN, "Crie a sua própria senha antes de continuar.")
    return sessao


SessaoAtual = Annotated[Sessao, Depends(exigir_senha_propria)]


def exigir_administrador(sessao: SessaoAtual):
    if not sessao.pode(permissoes.MUDAR_USUARIOS):
        raise HTTPException(HTTPStatus.FORBIDDEN, "Só o administrador entra aqui.")
    return sessao


SessaoDoAdministrador = Annotated[Sessao, Depends(exigir_administrador)]


def exigir_gestor(sessao: SessaoAtual):
    if not sessao.pode(permissoes.GERIR_EMPRESA):
        raise HTTPException(HTTPStatus.FORBIDDEN, "Só a conta Empresa entra aqui.")
    return sessao


SessaoDoGestor = Annotated[Sessao, Depends(exigir_gestor)]


def _erros_recentes(nome):
    limite = time.time() - BLOQUEIO_DE_LOGIN
    return [hora for hora in SENHAS_ERRADAS.get(nome, []) if hora > limite]


def contar_tentativa(nome):
    """Conta como erro antes de conferir a senha; se ela estiver certa, esquecer_senhas_erradas.

    Contar depois deixaria varias tentativas ao mesmo tempo passarem do limite.
    """
    with _CONTANDO:
        erros = _erros_recentes(nome)
        if len(erros) >= MAXIMO_DE_SENHAS_ERRADAS:
            raise HTTPException(HTTPStatus.TOO_MANY_REQUESTS,
                                "Muitas tentativas. Espere alguns minutos.")
        SENHAS_ERRADAS[nome] = [*erros, time.time()]


def esquecer_senhas_erradas(nome):
    SENHAS_ERRADAS.pop(nome, None)


def esperar():
    """Deixa lento quem tenta adivinhar senha ou convite."""
    time.sleep(ESPERA_APOS_SENHA_ERRADA)
