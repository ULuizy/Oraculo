"""O painel Nucleo: a alma, as anotacoes e a memoria.

Qualquer pessoa ve a propria memoria; so o administrador ve a de outros e muda tudo.
"""

from http import HTTPStatus

from fastapi import APIRouter, HTTPException

from app.api.esquemas import Conta, MudancaDeMemoria, MudancaDeTexto
from app.api.sessoes import SessaoAtual
from app.nucleo import armazem, memoria, permissoes, usuarios

rotas = APIRouter(prefix="/ia")


def _conferir(sessao, usuario, alterar):
    """(e-mail, administrador?) da memoria que a tela mostra ou muda."""
    alvo = usuarios.nome_padrao(usuario or sessao.usuario)
    administrador = sessao.pode(permissoes.EDITAR_IA)
    if (alterar or alvo != sessao.usuario) and not administrador:
        raise HTTPException(HTTPStatus.FORBIDDEN, "Só o administrador muda a alma e a memória.")
    if usuarios.hash_guardado(alvo) is None:
        raise HTTPException(HTTPStatus.NOT_FOUND, "Não existe essa conta.")
    return alvo, administrador


def _retrato(alvo, administrador, mudancas=()):
    with armazem.como(alvo):
        dados = memoria.retrato()
    return {**dados, "usuario": alvo, "pode_alterar": administrador,
            "pessoas": usuarios.listar_contas() if administrador else [],
            "mudancas": list(mudancas)}


@rotas.post("")
def ver(corpo: Conta, sessao: SessaoAtual):
    return _retrato(*_conferir(sessao, corpo.usuario, alterar=False))


@rotas.post("/texto")
def mudar_texto(corpo: MudancaDeTexto, sessao: SessaoAtual):
    """Troca a alma ou as anotacoes, que valem para todas as pessoas."""
    conta = _conferir(sessao, corpo.usuario, alterar=True)
    try:
        memoria.mudar_texto(corpo.nome, corpo.texto)
    except ValueError as motivo:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(motivo)) from motivo
    return _retrato(*conta)


@rotas.post("/memoria")
def mudar_memoria(corpo: MudancaDeMemoria, sessao: SessaoAtual):
    alvo, administrador = _conferir(sessao, corpo.usuario, alterar=True)
    try:
        with armazem.como(alvo):
            mudancas = memoria.mudar_item(corpo.acao, corpo.id, corpo.tipo, corpo.texto)
    except ValueError as motivo:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(motivo)) from motivo
    return _retrato(alvo, administrador, mudancas)
