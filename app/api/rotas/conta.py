"""Entrar, criar conta, trocar a senha e sair."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api import selo, sessoes
from app.api.esquemas import CadastroComConvite, CadastroDeEmpresa, Entrada, TrocaDeSenha
from app.api.sessoes import SessaoDeQuemEntrou
from app.nucleo import usuarios

rotas = APIRouter()


@rotas.get("/chave")
def chave_para_cifrar_a_senha():
    """A tela pede antes de mandar uma senha (selo.py). Vale por dois minutos."""
    return selo.chave_da_vez()


@rotas.get("/eu")
def quem_sou(sessao: Annotated[sessoes.Sessao | None, Depends(sessoes.sessao_aberta)]):
    """Quem entrou, ou null: ninguem ter entrado ainda nao e erro."""
    return sessao and sessao.para_a_tela()


@rotas.post("/entrar")
def entrar(corpo: Entrada, pedido: Request, resposta: Response):
    nome = usuarios.nome_padrao(corpo.nome)
    sessoes.contar_tentativa(nome, pedido)
    senha_hash = usuarios.conferir(nome, corpo.senha)
    if not senha_hash:
        sessoes.esperar()
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Usuário ou senha incorretos.")
    sessoes.esquecer_senhas_erradas(nome, pedido)
    return sessoes.abrir(pedido, resposta, nome, senha_hash).para_a_tela()


def _entrar_na_conta_nova(pedido, resposta, nome, cadastrar, *dados):
    try:
        senha_hash = cadastrar(*dados)
    except usuarios.ContaRecusada:
        sessoes.esperar()
        raise
    return sessoes.abrir(pedido, resposta, usuarios.nome_padrao(nome), senha_hash).para_a_tela()


@rotas.post("/cadastrar/empresa")
def cadastrar_empresa(corpo: CadastroDeEmpresa, pedido: Request, resposta: Response):
    """Aberto, sem convite: sempre uma empresa nova, que so ve o que e dela."""
    sessoes.contar_cadastro(pedido)
    return _entrar_na_conta_nova(pedido, resposta, corpo.nome, usuarios.cadastrar_empresa, corpo.empresa, corpo.nome, corpo.senha)


@rotas.post("/cadastrar/convite")
def cadastrar_com_convite(corpo: CadastroComConvite, pedido: Request, resposta: Response):
    """Para entrar numa empresa que ja existe."""
    return _entrar_na_conta_nova(pedido, resposta, corpo.nome, usuarios.cadastrar_com_convite, corpo.nome, corpo.senha, corpo.convite)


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
