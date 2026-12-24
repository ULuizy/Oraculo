"""A administracao (/admin), com login proprio. Fora entrar, sair e "eu", toda rota exige AdministradorAtual.

Cada secao tem as suas rotas, como no admin do Django. GET so le, e um clique le uma coisa so:
  GET  /contas?q=&o=&p=&situacao=   a lista: busca, ordem, pagina e os filtros da secao
  GET  /contas/ana@x.com            a ficha
  POST /contas/criar, /contas/acao e /contas/apagar (em varias), /contas/ana@x.com/salvar e /senha
"""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.api import sessoes, sessoes_do_administrador
from app.api.esquemas import (
    AcaoEmContas, AcaoEmNumeros, ContaEditada, ContaNova, ConviteNovo, EmpresaEditada, EmpresaNova, Entrada,
    MemoriaEditada, MemoriaNova, NomesParaApagar, NumerosParaApagar, SenhaDeOutro, TrocaDeSenha,
)
from app.api.sessoes_do_administrador import AdministradorAtual, TalvezAdministrador
from app.nucleo import administracao, administradores, secoes, usuarios

rotas = APIRouter(prefix="/admin")


def _contador(email):
    """Separado do login do chat: errar la nao bloqueia aqui."""
    return f"administrador {email}"


def _quem_entrou(email):
    """O menu vai junto: abrir a administracao custa um pedido so."""
    return {"email": email, "secoes": secoes.para_a_tela()}


@rotas.get("/eu")
def quem_sou(sessao: TalvezAdministrador):
    return sessao and _quem_entrou(sessao.email)


@rotas.post("/entrar")
def entrar(corpo: Entrada, pedido: Request, resposta: Response):
    email = usuarios.nome_padrao(corpo.nome)
    sessoes.contar_tentativa(_contador(email), pedido)
    senha_hash = administradores.conferir(email, corpo.senha)
    if not senha_hash:
        sessoes.esperar()
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "E-mail ou senha incorretos.")
    sessoes.esquecer_senhas_erradas(_contador(email), pedido)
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


@rotas.get("/totais")
def contar(_: AdministradorAtual):
    """Os numeros da pagina de inicio."""
    return secoes.totais()


def _do_endereco(pedido: Request, q: Annotated[str, Query(max_length=200)] = "", o: str = "",
                 p: Annotated[int, Query(ge=1, le=1_000_000)] = 1):
    """O que a lista mostra: q, o e p, como no Django; o resto sao os filtros da secao."""
    filtros = {nome: valor for nome, valor in pedido.query_params.items() if valor and nome not in ("q", "o", "p")}
    return {"busca": q, "ordem": o, "pagina": p, "filtros": filtros}


Listagem = Annotated[dict, Depends(_do_endereco)]


# ---------- contas (o ":path" aceita e-mail com barra)

@rotas.get("/contas")
def listar_contas(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("contas", **listagem)


@rotas.get("/contas/{conta:path}")
def abrir_conta(conta: str, _: AdministradorAtual):
    aberta = conta in sessoes.usuarios_com_sessao()  # sessao nao vencida no servidor, e nao "online"
    return {**secoes.abrir("contas", conta), "sessao_aberta": aberta}


@rotas.post("/contas/criar")
def criar_conta(corpo: ContaNova, sessao: AdministradorAtual):
    """A senha provisoria vai so nesta resposta."""
    return {"senha_nova": administracao.criar_conta(sessao.email, corpo.email, corpo.empresa),
            "id": usuarios.nome_padrao(corpo.email)}


@rotas.post("/contas/acao")
def agir_nas_contas(corpo: AcaoEmContas, sessao: AdministradorAtual):
    mudaram = administracao.agir_nas_contas(sessao.email, corpo.acao, corpo.ids)
    if corpo.acao == "desativar":
        _encerrar_sessoes(corpo.ids)
    return {"mudaram": mudaram}


@rotas.post("/contas/{conta:path}/salvar")
def salvar_conta(conta: str, corpo: ContaEditada, sessao: AdministradorAtual):
    novo = administracao.salvar_conta(sessao.email, conta, corpo.nome, corpo.email, corpo.papel_empresa, corpo.ativa)
    if novo != conta or not corpo.ativa:
        sessoes.encerrar_todas_de(conta)
    return {"id": novo}


@rotas.post("/contas/{conta:path}/senha")
def mudar_senha(conta: str, corpo: SenhaDeOutro, sessao: AdministradorAtual):
    """De qualquer conta. A senha vai so nesta resposta."""
    nova = administracao.mudar_senha(sessao.email, conta, corpo.nova, corpo.provisoria)
    sessoes.encerrar_todas_de(conta)
    return {"senha_nova": nova}


@rotas.post("/contas/apagar")
def apagar_contas(corpo: NomesParaApagar, sessao: AdministradorAtual):
    apagados, contas = administracao.apagar(sessao.email, "contas", corpo.ids, corpo.confirmacao)
    _encerrar_sessoes(contas)
    return {"apagados": apagados}


def _encerrar_sessoes(contas):
    for conta in contas:
        sessoes.encerrar_todas_de(conta)


# ---------- empresas

@rotas.get("/empresas")
def listar_empresas(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("empresas", **listagem)


@rotas.get("/empresas/opcoes")
def empresas_para_escolher(_: AdministradorAtual, so_ativas: bool = False):
    """Numero e nome, para o filtro das listas e para os formularios. So quando alguem vai escolher."""
    return secoes.empresas_para_escolher(so_ativas)


@rotas.get("/empresas/{numero:int}")
def abrir_empresa(numero: int, _: AdministradorAtual):
    return administracao.abrir_empresa(numero)


@rotas.post("/empresas/criar")
def criar_empresa(corpo: EmpresaNova, sessao: AdministradorAtual):
    return {"id": str(administracao.criar_empresa(sessao.email, corpo.nome))}


@rotas.post("/empresas/acao")
def agir_nas_empresas(corpo: AcaoEmNumeros, sessao: AdministradorAtual):
    mudaram = administracao.agir_nas_empresas(sessao.email, corpo.acao, corpo.ids)
    if corpo.acao == "desativar":
        _encerrar_sessoes(administracao.contas_das_empresas(corpo.ids))
    return {"mudaram": mudaram}


@rotas.post("/empresas/{numero:int}/salvar")
def salvar_empresa(numero: int, corpo: EmpresaEditada, sessao: AdministradorAtual):
    administracao.salvar_empresa(sessao.email, numero, corpo.nome, corpo.ativa, corpo.alma, corpo.anotacoes)
    if not corpo.ativa:
        _encerrar_sessoes(administracao.contas_das_empresas([numero]))
    return {}


@rotas.post("/empresas/apagar")
def apagar_empresas(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    """Com as contas, os convites, o banco conectado e os textos dela."""
    apagados, contas = administracao.apagar(sessao.email, "empresas", corpo.ids, corpo.confirmacao)
    _encerrar_sessoes(contas)
    return {"apagados": apagados}


# ---------- convites

@rotas.get("/convites")
def listar_convites(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("convites", **listagem)


@rotas.post("/convites/criar")
def criar_convite(corpo: ConviteNovo, sessao: AdministradorAtual):
    """O codigo vai so nesta resposta."""
    return {"convite": administracao.convidar(sessao.email, corpo.empresa)}


@rotas.get("/convites/{numero:int}")
def abrir_convite(numero: int, _: AdministradorAtual):
    return secoes.abrir("convites", numero)


@rotas.post("/convites/apagar")
def apagar_convites(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    apagados, _ = administracao.apagar(sessao.email, "convites", corpo.ids, corpo.confirmacao)
    return {"apagados": apagados}


# ---------- memorias

@rotas.get("/memorias")
def listar_memorias(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("memorias", **listagem)


@rotas.get("/memorias/{numero:int}")
def abrir_memoria(numero: int, _: AdministradorAtual):
    return secoes.abrir("memorias", numero)


@rotas.post("/memorias/criar")
def criar_memoria(corpo: MemoriaNova, _: AdministradorAtual):
    return {"mudancas": administracao.criar_memoria(corpo.conta, corpo.tipo, corpo.texto)}


@rotas.post("/memorias/acao")
def agir_nas_memorias(corpo: AcaoEmNumeros, _: AdministradorAtual):
    return {"mudaram": administracao.agir_nas_memorias(corpo.acao, corpo.ids)}


@rotas.post("/memorias/{numero:int}/salvar")
def trocar_memoria(numero: int, corpo: MemoriaEditada, _: AdministradorAtual):
    return {"mudancas": administracao.trocar_memoria(numero, corpo.texto)}


@rotas.post("/memorias/apagar")
def apagar_memorias(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    apagados, _ = administracao.apagar(sessao.email, "memorias", corpo.ids, corpo.confirmacao)
    return {"apagados": apagados}


# ---------- administradores, filtros e bancos: nao se criam aqui

@rotas.get("/administradores")
def listar_administradores(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("administradores", **listagem)


@rotas.get("/administradores/{email:path}")
def abrir_administrador(email: str, _: AdministradorAtual):
    return secoes.abrir("administradores", email)


@rotas.post("/administradores/{email:path}/senha")
def mudar_senha_de_administrador(email: str, corpo: SenhaDeOutro, sessao: AdministradorAtual):
    """As sessoes abertas dele caem sozinhas: valem so com a senha antiga."""
    return {"senha_nova": administracao.mudar_senha_de_administrador(sessao.email, email, corpo.nova)}


@rotas.post("/administradores/apagar")
def apagar_administradores(corpo: NomesParaApagar, sessao: AdministradorAtual):
    apagados, _ = administracao.apagar(sessao.email, "administradores", corpo.ids, corpo.confirmacao)
    return {"apagados": apagados}


@rotas.get("/filtros")
def listar_filtros(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("filtros", **listagem)


@rotas.get("/filtros/{numero:int}")
def abrir_filtro(numero: int, _: AdministradorAtual):
    return secoes.abrir("filtros", numero)


@rotas.post("/filtros/apagar")
def apagar_filtros(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    apagados, contas = administracao.apagar(sessao.email, "filtros", corpo.ids, corpo.confirmacao)
    sessoes.recomecar_conversas_de(contas)
    return {"apagados": apagados}


@rotas.get("/bancos")
def listar_bancos(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("bancos", **listagem)


@rotas.get("/bancos/{numero:int}")
def abrir_banco(numero: int, _: AdministradorAtual):
    return secoes.abrir("bancos", numero)


@rotas.get("/inteligencias")
def listar_inteligencias(listagem: Listagem, _: AdministradorAtual):
    return secoes.listar("inteligencias", **listagem)


@rotas.get("/inteligencias/{empresa:int}")
def abrir_inteligencia(empresa: int, _: AdministradorAtual):
    return secoes.abrir("inteligencias", empresa)


@rotas.post("/inteligencias/apagar")
def apagar_inteligencias(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    """O token e apagado, e a empresa volta para a IA deste servidor."""
    return {"apagados": administracao.apagar(sessao.email, "inteligencias", corpo.ids, corpo.confirmacao)[0]}


@rotas.post("/bancos/apagar")
def apagar_bancos(corpo: NumerosParaApagar, sessao: AdministradorAtual):
    """A empresa fica sem banco (se era o de hoje), e os funcionarios voltam a nao ver nada."""
    apagados, contas = administracao.apagar(sessao.email, "bancos", corpo.ids, corpo.confirmacao)
    sessoes.recomecar_conversas_de(contas)
    return {"apagados": apagados}
