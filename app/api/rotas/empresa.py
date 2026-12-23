"""A pagina Empresa: a conta Empresa (o "gestor", no codigo) cuida dos funcionarios
e do que cada um ve.

A empresa nunca vem do pedido: e sempre a de quem entrou.
"""

from fastapi import APIRouter

from app.api import sessoes
from app.api.esquemas import (
    Alcance, Chave, Conta, ContaParaApagar, MudancaDeAcesso, MudancaDeConta,
)
from app.api.sessoes import SessaoDoGestor
from app.nucleo import armazem, contas, gestao, usuarios
from app.nucleo.filtros import Filtro

rotas = APIRouter(prefix="/empresa")


@rotas.post("")
def ver(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return gestao.painel()


@rotas.post("/funcionario")
def criar_funcionario(corpo: Conta, sessao: SessaoDoGestor):
    """A conta nasce com uma senha provisoria, que vai so nesta resposta."""
    with armazem.como(sessao.usuario):
        return {"senha_nova": gestao.criar_funcionario(corpo.usuario)}


@rotas.post("/convite")
def convidar(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return {"convite": gestao.convidar(), "dias": gestao.DIAS_DO_CONVITE}


@rotas.post("/mudar")
def mudar_conta(corpo: MudancaDeConta, sessao: SessaoDoGestor):
    """Nome ou e-mail, com as regras de sempre (contas.mudar). A senha tem rota propria."""
    if corpo.campo == "senha":
        raise usuarios.ContaRecusada("Use o botão Gerar senha nova.")
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        mudanca = contas.mudar(alvo, corpo.campo, corpo.valor)
    if alvo == sessao.usuario:
        sessao.acompanhar(corpo.campo, mudanca)
    with armazem.como(sessao.usuario):
        return gestao.painel()


@rotas.post("/senha")
def gerar_senha(corpo: Conta, sessao: SessaoDoGestor):
    """Uma senha provisoria; ela vai so nesta resposta."""
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        nova = gestao.gerar_senha(alvo)
    sessoes.encerrar_todas_de(alvo)
    return {"senha_nova": nova}


@rotas.post("/apagar")
def apagar_conta(corpo: ContaParaApagar, sessao: SessaoDoGestor):
    """Apaga para sempre a conta de um funcionario; o e-mail digitado confirma."""
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        if usuarios.nome_padrao(corpo.confirmacao) != alvo:
            raise usuarios.ContaRecusada(usuarios.CONFIRME_O_EMAIL)
        gestao.apagar(alvo)
        sessoes.encerrar_todas_de(alvo)
        return gestao.painel()


@rotas.post("/gestor")
def mudar_gestor(corpo: Chave, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        gestao.mudar_gestor(usuarios.nome_padrao(corpo.usuario), corpo.ligar)
        return gestao.painel()


@rotas.post("/situacao")
def ativar(corpo: Chave, sessao: SessaoDoGestor):
    """Ativa ou desativa uma conta; as sessoes de quem foi desativado caem na hora."""
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        gestao.ativar(alvo, corpo.ligar)
        sessoes.encerrar_todas_de(alvo)
        return gestao.painel()


def _filtros(corpo):
    return [Filtro(filtro.nome, tuple(filtro.valores), filtro.regras) for filtro in corpo.filtros]


@rotas.post("/acesso")
def mudar_acesso(corpo: MudancaDeAcesso, sessao: SessaoDoGestor):
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        gestao.mudar_acesso(alvo, corpo.ve_tudo, _filtros(corpo))
        sessoes.recomecar_conversas_de({alvo})
        return gestao.painel()


@rotas.post("/estrutura")
def ver_estrutura(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return gestao.estrutura()


@rotas.post("/alcance")
def ver_alcance(corpo: Alcance, sessao: SessaoDoGestor):
    """O que esses filtros deixariam a pessoa ver, antes de salvar."""
    with armazem.como(sessao.usuario):
        return gestao.alcance(_filtros(corpo))
