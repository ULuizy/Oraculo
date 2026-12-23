"""A tela de administracao. Todas as rotas exigem o papel de administrador."""

from fastapi import APIRouter

from app.api import sessoes
from app.api.esquemas import Conta, ContaParaApagar, MudancaDeConta
from app.api.sessoes import SessaoDoAdministrador
from app.nucleo import administracao, armazem, contas, usuarios

rotas = APIRouter(prefix="/admin")


def _ficha(usuario):
    return {"usuario": usuario, "papeis": administracao.historico_dos_papeis(usuario),
            "memoria": administracao.memoria_completa(usuario)}


@rotas.post("")
def ver(sessao: SessaoDoAdministrador):
    return {
        "eu": sessao.usuario,
        "contas": administracao.contas(),
        "com_sessao": sessoes.usuarios_com_sessao(),
        "convites": administracao.convites(),
        "so_no_pc": [{"acao": acao, "comando": comando}
                     for acao, comando in administracao.SO_NO_PC],
    }


@rotas.post("/conta")
def ver_conta(corpo: Conta, _: SessaoDoAdministrador):
    return _ficha(usuarios.nome_padrao(corpo.usuario))


@rotas.post("/mudar")
def mudar_conta(corpo: MudancaDeConta, sessao: SessaoDoAdministrador):
    """Muda nome, e-mail ou senha de uma conta, com as regras do comando /usuario."""
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        mudanca = contas.mudar(alvo, corpo.campo, corpo.valor)
    if alvo == sessao.usuario:  # a propria conta: esta sessao acompanha a mudanca
        sessao.usuario = mudanca.conta
        sessao.apelido = mudanca.valor if corpo.campo == "nome" else sessao.apelido
    ficha = _ficha(mudanca.conta)
    if corpo.campo == "senha":  # a senha gerada vai so nesta resposta: nao fica em lugar nenhum
        ficha["senha_nova"] = mudanca.valor
    return ficha


@rotas.post("/apagar")
def apagar_conta(corpo: ContaParaApagar, sessao: SessaoDoAdministrador):
    """Apaga uma conta para sempre; as sessoes dela caem junto."""
    alvo = usuarios.nome_padrao(corpo.usuario)
    with armazem.como(sessao.usuario):
        contas.apagar(alvo, corpo.confirmacao)
    sessoes.encerrar_todas_de(alvo)
    return {"apagada": alvo}
