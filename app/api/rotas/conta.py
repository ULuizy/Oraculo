"""Entrar, criar conta, trocar a senha e sair."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api import sessoes
from app.api.esquemas import Cadastro, Entrada, TrocaDeSenha
from app.api.sessoes import SessaoDeQuemEntrou
from app.nucleo import usuarios

rotas = APIRouter()


@rotas.get("/eu")
def quem_sou(sessao: Annotated[sessoes.Sessao | None, Depends(sessoes.sessao_aberta)]):
    """Quem entrou, ou null: ninguem ter entrado ainda nao e erro."""
    return sessao and sessao.para_a_tela()


@rotas.post("/entrar")
def entrar(corpo: Entrada, pedido: Request, resposta: Response):
    nome = usuarios.nome_padrao(corpo.nome)
    sessoes.contar_tentativa(nome)
    senha_hash = usuarios.conferir(nome, corpo.senha)
    if not senha_hash:
        sessoes.esperar()
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Usuário ou senha incorretos.")
    sessoes.esquecer_senhas_erradas(nome)
    return sessoes.abrir(pedido, resposta, nome, senha_hash).para_a_tela()


@rotas.post("/cadastrar")
def cadastrar(corpo: Cadastro, pedido: Request, resposta: Response):
    try:
        senha_hash = usuarios.cadastrar(corpo.nome, corpo.senha, corpo.convite)
    except usuarios.ContaRecusada:
        sessoes.esperar()
        raise
    nome = usuarios.nome_padrao(corpo.nome)
    return sessoes.abrir(pedido, resposta, nome, senha_hash).para_a_tela()


@rotas.post("/senha")
def trocar_senha(corpo: TrocaDeSenha, sessao: SessaoDeQuemEntrou):
    sessoes.contar_tentativa(sessao.usuario)
    try:
        # as outras sessoes desse usuario caem sozinhas; esta continua
        sessao.senha_hash = usuarios.trocar_senha(sessao.usuario, corpo.atual, corpo.nova)
    except usuarios.SenhaAtualErrada:
        sessoes.esperar()
        raise
    except usuarios.ContaRecusada:  # a atual estava certa; so a nova nao serve
        sessoes.esquecer_senhas_erradas(sessao.usuario)
        raise
    sessoes.esquecer_senhas_erradas(sessao.usuario)
    sessao.senha_provisoria = None
    return {}


@rotas.post("/sair")
def sair(pedido: Request, resposta: Response):
    sessoes.encerrar(pedido, resposta)
    return {}
