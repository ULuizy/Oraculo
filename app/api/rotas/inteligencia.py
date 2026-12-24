"""Pagina Empresa, aba Inteligencia artificial: a IA deste servidor ou a da nuvem, com o token da empresa.

So a conta Empresa, e so a propria: o numero da empresa nunca vem do pedido. O token entra cifrado
(selo.py) e nunca sai em resposta nenhuma.
"""

from fastapi import APIRouter

from app.api import sessoes
from app.api.esquemas import ModeloDaIA, ProvedorDaIA
from app.api.sessoes import SessaoDoGestor
from app.nucleo import armazem, conexoes, inteligencias

rotas = APIRouter(prefix="/empresa/ia")


@rotas.get("")
def ver(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return inteligencias.situacao()


@rotas.post("/modelos")
def listar_modelos(corpo: ProvedorDaIA, sessao: SessaoDoGestor):
    """Pergunta ao provedor o que o token alcanca. Nada e guardado."""
    with armazem.como(sessao.usuario):
        return inteligencias.modelos(corpo.provedor, corpo.token)


@rotas.post("/escolher")
def escolher(corpo: ModeloDaIA, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        inteligencias.escolher(corpo.provedor, corpo.token, corpo.modelo)
        # o que ja foi dito foi dito a outra IA: nao vai para esta
        sessoes.recomecar_conversas_de(conexoes.contas_da_empresa())
        return inteligencias.situacao()


@rotas.post("/desligar")
def desligar(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        inteligencias.voltar_para_a_local()
        return inteligencias.situacao()
