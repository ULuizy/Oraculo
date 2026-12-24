"""Quem esta conversando (o administrador tem a sessao dele, em sessoes_do_administrador.py): o cookie, as sessoes abertas e o bloqueio por senha errada.

Tudo fica na memoria do servidor: reiniciar pede login de novo, e so pode haver um processo.
"""

import secrets
import threading
import time
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from app.api.protecao import veio_por_https
from app.nucleo import armazem, inteligencias, permissoes, usuarios

COOKIE = "oraculo_sessao"
VALIDADE_DA_SESSAO = 12 * 3600  # segundos
ESPERA_APOS_SENHA_ERRADA = 1
MAXIMO_DE_SENHAS_ERRADAS = 5  # seguidas, no mesmo usuario
BLOQUEIO_DE_LOGIN = 300  # segundos
MAXIMO_POR_ORIGEM = 20  # senhas erradas, somando todas as contas (um escritorio inteiro pode ter um endereco so)
CADASTROS_POR_ORIGEM = 5  # tentativas de cadastrar empresa
JANELA_DO_CADASTRO = 3600  # segundos
MUITAS_TENTATIVAS = "Muitas tentativas. Espere alguns minutos."
SAUDACAO = "Oi{}! Eu sou o Oráculo. O que você quer descobrir hoje?"

SESSOES = {}  # valor do cookie -> Sessao
SENHAS_ERRADAS = {}  # conta ou origem -> horarios das tentativas recentes
_CONTANDO = threading.Lock()


class Sessao:
    def __init__(self, usuario, senha_hash, apelido=None):
        self.usuario = usuario  # o e-mail (ou o nome, nas contas antigas)
        self.senha_hash = senha_hash  # se a senha mudar, a sessao deixa de valer
        self.expira = time.time() + VALIDADE_DA_SESSAO
        self.apelido = apelido
        self.senha_provisoria = None  # {"por", "quando"}: gerada pelo gestor, falta a pessoa criar a dela
        self.saudacao = SAUDACAO.format(f", {apelido}" if apelido else "")
        self.vez = threading.Lock()  # com a IA na nuvem, uma pergunta por vez em cada sessao
        self.recomecar()

    def recomecar(self):
        # a saudacao no historico faz o modelo saber com quem fala
        self.historico = [{"role": "assistant", "content": self.saudacao}]

    def acompanhar(self, campo, mudanca):
        """A pessoa mudou a propria conta: esta sessao continua valendo."""
        self.usuario = mudanca.conta
        self.apelido = mudanca.valor if campo == "nome" else self.apelido

    def gere_a_empresa(self):
        with armazem.como(self.usuario):
            return permissoes.gere_a_empresa()

    def _ia(self):
        with armazem.como(self.usuario):
            return inteligencias.nome_na_tela()

    def para_a_tela(self):
        return {"usuario": self.usuario, "nome": self.apelido or self.usuario,
                "saudacao": self.saudacao,
                "gestor": self.gere_a_empresa(),
                "ia": self._ia(),  # quem responde; "" = a IA deste servidor
                "senha_provisoria": self.senha_provisoria}


def gravar_cookie(pedido, resposta, nome, valor, validade, caminho="/"):
    resposta.set_cookie(
        nome, valor, max_age=validade, path=caminho, httponly=True, samesite="strict",
        secure=veio_por_https(pedido),
    )


def abrir(pedido: Request, resposta: Response, nome, senha_hash):
    token = secrets.token_urlsafe(32)
    sessao = Sessao(nome, senha_hash, usuarios.apelido(nome))
    sessao.senha_provisoria = usuarios.senha_provisoria(nome)
    SESSOES[token] = sessao
    gravar_cookie(pedido, resposta, COOKIE, token, VALIDADE_DA_SESSAO)
    return sessao


def encerrar(pedido: Request, resposta: Response):
    SESSOES.pop(pedido.cookies.get(COOKIE), None)
    gravar_cookie(pedido, resposta, COOKIE, "", 0)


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


def exigir_gestor(sessao: SessaoAtual):
    if not sessao.gere_a_empresa():
        raise HTTPException(HTTPStatus.FORBIDDEN, "Só a conta Empresa entra aqui.")
    return sessao


SessaoDoGestor = Annotated[Sessao, Depends(exigir_gestor)]


def _recentes(chave, janela):
    limite = time.time() - janela
    return [hora for hora in SENHAS_ERRADAS.get(chave, []) if hora > limite]


def _origem(pedido):
    """De onde vem, pelo tunel (o uvicorn le o X-Forwarded-For dele). Deste PC, ou sem essa informacao: None,
    porque contar todos juntos deixaria um estranho bloquear todo mundo."""
    endereco = pedido.client.host if pedido and pedido.client else ""
    return None if endereco in ("", "127.0.0.1", "::1") else f"origem {endereco}"


def contar_tentativa(nome, pedido=None):
    """Conta como erro antes de conferir a senha; se ela estiver certa, esquecer_senhas_erradas.

    Contar depois deixaria varias tentativas ao mesmo tempo passarem do limite. Conta por conta e por
    origem: a mesma senha tentada em muitas contas tambem para.
    """
    limites = {nome: MAXIMO_DE_SENHAS_ERRADAS, _origem(pedido): MAXIMO_POR_ORIGEM}
    limites.pop(None, None)
    with _CONTANDO:
        for chave in [c for c in SENHAS_ERRADAS if not _recentes(c, JANELA_DO_CADASTRO)]:
            del SENHAS_ERRADAS[chave]  # nomes inventados nao podem encher a memoria
        erros = {chave: _recentes(chave, BLOQUEIO_DE_LOGIN) for chave in limites}
        if any(len(erros[chave]) >= maximo for chave, maximo in limites.items()):
            raise HTTPException(HTTPStatus.TOO_MANY_REQUESTS, MUITAS_TENTATIVAS)
        for chave, horas in erros.items():
            SENHAS_ERRADAS[chave] = [*horas, time.time()]


def esquecer_senhas_erradas(nome, pedido=None):
    with _CONTANDO:
        SENHAS_ERRADAS.pop(nome, None)
        if da_origem := SENHAS_ERRADAS.get(_origem(pedido)):
            da_origem.pop()  # so esta tentativa: acertar uma conta nao perdoa os erros nas outras


def contar_cadastro(pedido):
    """O cadastro aberto, por origem: um estranho sozinho nao gasta o limite de todos."""
    if not (origem := _origem(pedido)):
        return
    with _CONTANDO:
        feitos = _recentes(f"cadastro {origem}", JANELA_DO_CADASTRO)
        if len(feitos) >= CADASTROS_POR_ORIGEM:
            raise HTTPException(HTTPStatus.TOO_MANY_REQUESTS, MUITAS_TENTATIVAS)
        SENHAS_ERRADAS[f"cadastro {origem}"] = [*feitos, time.time()]


def esperar():
    """Deixa lento quem tenta adivinhar senha ou convite."""
    time.sleep(ESPERA_APOS_SENHA_ERRADA)
