"""Pagina Empresa, aba Banco de dados: a empresa conecta o banco dela.

So a conta Empresa, e so a propria: o numero da empresa nunca vem do pedido. A senha entra, mas
nunca sai em resposta nenhuma.
"""

from fastapi import APIRouter

from app.api import sessoes
from app.api.esquemas import BancoParaConectar, BancoParaTestar
from app.api.sessoes import SessaoDoGestor
from app.nucleo import armazem, conexoes, empresas
from app.nucleo.conectores import rede

rotas = APIRouter(prefix="/empresa/banco")


def _situacao():
    return {"conexao": conexoes.resumo(empresas.atual().id), "tipos": conexoes.tipos()}


@rotas.post("")
def ver(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return _situacao()


@rotas.post("/ip")
def ver_ip(sessao: SessaoDoGestor):
    """O IP que a empresa libera no provedor. So quando ela pede: a resposta vem de fora."""
    return rede.ip_do_oraculo()


@rotas.post("/testar")
def testar(corpo: BancoParaTestar, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return conexoes.testar(corpo.pedido())


@rotas.post("/conectar")
def conectar(corpo: BancoParaConectar, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        trocou = conexoes.conectar(corpo.pedido(), corpo.schemas)
        sessoes.recomecar_conversas_de(conexoes.contas_da_empresa())
        return {**_situacao(), "acessos_recomecaram": trocou}


@rotas.post("/desconectar")
def desconectar(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        conexoes.desconectar()
        sessoes.recomecar_conversas_de(conexoes.contas_da_empresa())
        return _situacao()
