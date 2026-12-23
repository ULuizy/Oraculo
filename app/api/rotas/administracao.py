"""A administracao (/admin), com login proprio. Fora entrar, sair e "eu", toda rota exige AdministradorAtual."""

from http import HTTPStatus

from fastapi import APIRouter, HTTPException, Request, Response

from app.api import sessoes, sessoes_do_administrador
from app.api.esquemas import (
    AcaoEmVarios, Conta, ContaEditada, ContaNova, ContaParaApagar, ConviteNovo, EmpresaEditada, Entrada, Listagem,
    MemoriaEditada, Registro, TrocaDeSenha,
)
from app.api.sessoes_do_administrador import AdministradorAtual, TalvezAdministrador
from app.nucleo import administracao, administradores, usuarios

rotas = APIRouter(prefix="/admin")


def _contador(email):
    """Separado do login do chat: errar la nao bloqueia aqui."""
    return f"administrador {email}"


def _quem_entrou(email):
    """O menu vai junto: abrir a administracao custa um pedido so."""
    return {"email": email, "secoes": administracao.secoes_para_a_tela()}


@rotas.get("/eu")
def quem_sou(sessao: TalvezAdministrador):
    return sessao and _quem_entrou(sessao.email)


@rotas.post("/entrar")
def entrar(corpo: Entrada, pedido: Request, resposta: Response):
    email = usuarios.nome_padrao(corpo.nome)
    sessoes.contar_tentativa(_contador(email))
    senha_hash = administradores.conferir(email, corpo.senha)
    if not senha_hash:
        sessoes.esperar()
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "E-mail ou senha incorretos.")
    sessoes.esquecer_senhas_erradas(_contador(email))
    sessoes_do_administrador.abrir(pedido, resposta, email, senha_hash)
    return _quem_entrou(email)


@rotas.post("/sair")
def sair(pedido: Request, resposta: Response):
    sessoes_do_administrador.encerrar(pedido, resposta)
    return {}


@rotas.post("/senha")
def trocar_a_propria_senha(corpo: TrocaDeSenha, sessao: AdministradorAtual):
    contador = _contador(sessao.email)
    sessoes.contar_tentativa(contador)
    try:  # as outras sessoes caem sozinhas; esta continua
        sessao.senha_hash = administradores.trocar_senha(sessao.email, corpo.atual, corpo.nova)
    except usuarios.SenhaAtualErrada:
        sessoes.esperar()
        raise
    except usuarios.ContaRecusada:  # a atual estava certa; so a nova nao serve
        sessoes.esquecer_senhas_erradas(contador)
        raise
    sessoes.esquecer_senhas_erradas(contador)
    return {}


@rotas.post("/totais")
def contar(_: AdministradorAtual):
    return administracao.totais()


@rotas.post("/empresas")
def empresas_para_escolher(_: AdministradorAtual):
    """As ativas, para os formularios de conta e de convite."""
    return administracao.empresas_para_escolher(so_ativas=True)


@rotas.post("/lista")
def listar(corpo: Listagem, _: AdministradorAtual):
    return administracao.listar(corpo.secao, corpo.busca, corpo.filtros, corpo.ordem, corpo.pagina)


@rotas.post("/registro")
def abrir(corpo: Registro, _: AdministradorAtual):
    registro = administracao.abrir(corpo.secao, corpo.id)
    if corpo.secao == "contas":  # sessao nao vencida no servidor, e nao "online"
        registro["sessao_aberta"] = corpo.id in sessoes.usuarios_com_sessao()
    return registro


@rotas.post("/acao")
def agir(corpo: AcaoEmVarios, sessao: AdministradorAtual):
    mudaram = administracao.agir(sessao.email, corpo.secao, corpo.acao, corpo.ids)
    if (corpo.secao, corpo.acao) == ("contas", "desativar"):
        for conta in corpo.ids:
            sessoes.encerrar_todas_de(conta)
    if (corpo.secao, corpo.acao) == ("empresas", "desativar"):
        for empresa in corpo.ids:
            _encerrar_a_empresa(int(empresa))
    return {"mudaram": mudaram}


def _encerrar_a_empresa(numero):
    for conta in administracao.contas_da_empresa(numero):
        sessoes.encerrar_todas_de(conta)


@rotas.post("/contas/criar")
def criar_conta(corpo: ContaNova, sessao: AdministradorAtual):
    """A senha provisoria vai so nesta resposta."""
    return {"senha_nova": administracao.criar_conta(sessao.email, corpo.email, corpo.empresa),
            "id": usuarios.nome_padrao(corpo.email)}


@rotas.post("/contas/salvar")
def salvar_conta(corpo: ContaEditada, sessao: AdministradorAtual):
    novo = administracao.salvar_conta(
        sessao.email, corpo.usuario, corpo.nome, corpo.email, corpo.papel_empresa, corpo.ativa)
    if novo != corpo.usuario or not corpo.ativa:
        sessoes.encerrar_todas_de(corpo.usuario)
    return {"id": novo}


@rotas.post("/contas/senha")
def gerar_senha(corpo: Conta, sessao: AdministradorAtual):
    nova = administracao.gerar_senha(sessao.email, corpo.usuario)
    sessoes.encerrar_todas_de(corpo.usuario)
    return {"senha_nova": nova}


@rotas.post("/contas/apagar")
def apagar_conta(corpo: ContaParaApagar, sessao: AdministradorAtual):
    administracao.apagar_conta(sessao.email, corpo.usuario, corpo.confirmacao)
    sessoes.encerrar_todas_de(corpo.usuario)
    return {}


@rotas.post("/empresas/salvar")
def salvar_empresa(corpo: EmpresaEditada, sessao: AdministradorAtual):
    numero = administracao.salvar_empresa(sessao.email, corpo.id, corpo.nome, corpo.ativa, corpo.alma, corpo.anotacoes)
    if not corpo.ativa:
        _encerrar_a_empresa(numero)
    return {"id": str(numero)}


@rotas.post("/convites/criar")
def convidar(corpo: ConviteNovo, sessao: AdministradorAtual):
    """O codigo vai so nesta resposta."""
    return {"convite": administracao.convidar(sessao.email, corpo.empresa)}


@rotas.post("/memorias/salvar")
def salvar_memoria(corpo: MemoriaEditada, _: AdministradorAtual):
    return {"mudancas": administracao.salvar_memoria(corpo.id, corpo.conta, corpo.tipo, corpo.texto)}
