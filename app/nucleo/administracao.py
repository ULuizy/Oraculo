"""A administracao do Oraculo, no estilo do admin do Django: cada secao e uma tabela que se lista, busca,
filtra e ordena do mesmo jeito.

SECOES diz o que aparece de cada uma. O SQL sai so daqui: o pedido escolhe nomes que ja existem, e os
valores vao sempre como parametro. Nunca aparecem o hash da senha, o codigo de um convite nem o
endereco do banco de uma empresa.

Quem muda e uma funcao do banco (scripts/preparar_memoria.py), que confere la dentro se quem pede e
administrador. Criar administrador continua so no PC (usuarios.bat superusuario).
"""

import secrets
from datetime import datetime
from typing import NamedTuple

from app.nucleo import armazem, empresas, gestao, memoria, usuarios
from app.nucleo.conectores import TIPOS

POR_PAGINA = 50
TEM_PAPEL = "EXISTS (SELECT 1 FROM papeis p WHERE lower(p.usuario) = u.nome AND p.papel = 'empresa' AND p.revogado_em IS NULL)"
TEM_BANCO = "EXISTS (SELECT 1 FROM conexoes c WHERE c.empresa_id = e.id AND c.desconectada_em IS NULL)"


class NaoExiste(Exception):
    """Secao, acao ou registro que nao existe."""


class Coluna(NamedTuple):
    nome: str
    rotulo: str
    sql: str
    tipo: str = "texto"  # texto, numero, data ou sim_nao


class Filtro(NamedTuple):
    nome: str
    rotulo: str
    opcoes: dict  # valor -> (rotulo, condicao)


class Secao(NamedTuple):
    nome: str
    rotulo: str
    um: str  # o nome de um registro so
    grupo: str
    origem: str
    chave: str  # vazia: o registro nao abre
    colunas: tuple
    ordem: str  # a coluna de sempre; "-" na frente: do maior para o menor
    desempate: str
    busca: tuple = ()
    filtros: tuple = ()
    empresa: str = ""  # a coluna com o numero da empresa, para filtrar por ela
    acoes: dict = {}
    cria: bool = False


def _situacao(coluna, sim="Ativas", nao="Desativadas"):
    return Filtro("situacao", "Situação", {"sim": (sim, f"{coluna} IS NULL"), "nao": (nao, f"{coluna} IS NOT NULL")})


SECOES = {secao.nome: secao for secao in (
    Secao(
        "contas", "Contas", "conta", "Contas e acesso",
        "usuarios u LEFT JOIN empresas e ON e.id = u.empresa_id", "u.nome",
        (Coluna("usuario", "E-mail", "u.nome"), Coluna("nome", "Nome", "u.apelido"), Coluna("empresa", "Empresa", "e.nome"),
         Coluna("papel_empresa", "Conta Empresa", TEM_PAPEL, "sim_nao"), Coluna("ve_tudo", "Vê tudo", "u.ve_tudo", "sim_nao"),
         Coluna("memorias", "Memórias", "(SELECT count(*) FROM lembrancas l WHERE l.usuario = u.nome AND l.esquecida_em IS NULL)", "numero"),
         Coluna("criada_em", "Criada em", "u.criado_em", "data"), Coluna("ativa", "Ativa", "u.desativado_em IS NULL", "sim_nao")),
        "usuario", "u.nome", busca=("u.nome", "u.apelido"), empresa="u.empresa_id", cria=True,
        filtros=(_situacao("u.desativado_em"),
                 Filtro("papel", "Tipo de conta", {"empresa": ("Empresa", TEM_PAPEL), "funcionario": ("Funcionário", f"NOT {TEM_PAPEL}")})),
        acoes={"ativar": "Ativar as contas escolhidas", "desativar": "Desativar as contas escolhidas",
               "dar_empresa": "Dar o papel Empresa", "tirar_empresa": "Tirar o papel Empresa"}),
    Secao(
        "empresas", "Empresas", "empresa", "Contas e acesso", "empresas e", "e.id",
        (Coluna("nome", "Nome", "e.nome"), Coluna("contas", "Contas", "(SELECT count(*) FROM usuarios u WHERE u.empresa_id = e.id)", "numero"),
         Coluna("banco", "Banco conectado", TEM_BANCO, "sim_nao"), Coluna("criada_em", "Criada em", "e.criada_em", "data"),
         Coluna("ativa", "Ativa", "e.desativada_em IS NULL", "sim_nao")),
        "nome", "e.id", busca=("e.nome",), cria=True,
        filtros=(_situacao("e.desativada_em"),
                 Filtro("banco", "Banco de dados", {"sim": ("Conectado", TEM_BANCO), "nao": ("Sem banco", f"NOT {TEM_BANCO}")})),
        acoes={"ativar": "Ativar as empresas escolhidas", "desativar": "Desativar as empresas escolhidas"}),
    Secao(
        "convites", "Convites", "convite", "Contas e acesso", "convites c LEFT JOIN empresas e ON e.id = c.empresa_id", "",
        (Coluna("empresa", "Empresa", "e.nome"), Coluna("cria", "Cria", "CASE WHEN c.para_empresa THEN 'Conta Empresa' ELSE 'Funcionário' END"),
         Coluna("situacao", "Situação", "CASE WHEN c.usado_em IS NOT NULL THEN 'Usado' WHEN c.expira_em <= now() THEN 'Vencido' ELSE 'Válido' END"),
         Coluna("expira_em", "Vence em", "c.expira_em", "data"), Coluna("usado_por", "Usado por", "c.usado_por"),
         Coluna("usado_em", "Usado em", "c.usado_em", "data")),
        "-expira_em", "c.codigo_hash", busca=("c.usado_por",), empresa="c.empresa_id", cria=True,
        filtros=(Filtro("situacao", "Situação", {
            "valido": ("Válidos", "c.usado_em IS NULL AND c.expira_em > now()"), "usado": ("Usados", "c.usado_em IS NOT NULL"),
            "vencido": ("Vencidos", "c.usado_em IS NULL AND c.expira_em <= now()")}),)),
    Secao(
        "administradores", "Administradores", "administrador", "Contas e acesso", "administradores a", "a.email",
        (Coluna("email", "E-mail", "a.email"), Coluna("nome", "Nome", "a.nome"), Coluna("criado_em", "Criado em", "a.criado_em", "data"),
         Coluna("ativo", "Ativo", "a.desativado_em IS NULL", "sim_nao")),
        "email", "a.email", busca=("a.email",)),
    Secao(
        "memorias", "Memórias", "memória", "Conversas", "lembrancas l LEFT JOIN usuarios u ON u.nome = l.usuario", "l.id",
        (Coluna("texto", "Texto", "l.texto"), Coluna("conta", "Conta", "l.usuario"), Coluna("tipo", "Tipo", "l.tipo"),
         Coluna("criada_em", "Guardada em", "l.criada_em", "data"), Coluna("esquecida_em", "Esquecida em", "l.esquecida_em", "data")),
        "-criada_em", "l.id", busca=("l.texto", "l.usuario"), empresa="u.empresa_id", cria=True,
        filtros=(_situacao("l.esquecida_em", "Guardadas", "Esquecidas"),
                 Filtro("tipo", "Tipo", {"fato": ("Fato", "l.tipo = 'fato'"), "jeito": ("Jeito", "l.tipo = 'jeito'")})),
        acoes={"esquecer": "Esquecer as memórias escolhidas"}),
    Secao(
        "filtros", "Filtros dos funcionários", "filtro", "Dados das empresas",
        "filtros_da_pessoa f LEFT JOIN usuarios u ON u.nome = f.usuario LEFT JOIN empresas e ON e.id = u.empresa_id", "f.id",
        (Coluna("nome", "Filtro", "f.nome"), Coluna("conta", "Conta", "f.usuario"), Coluna("empresa", "Empresa", "e.nome"),
         Coluna("valores", "Valores", "array_to_string(f.valores, ', ')"),
         Coluna("regras", "Onde se aplica", "(SELECT string_agg(r.key || ': ' || coalesce(r.value, 'livre'), ', ' ORDER BY r.key) FROM jsonb_each_text(f.regras) r)"),
         Coluna("criado_em", "Criado em", "f.criado_em", "data"), Coluna("ativo", "Vale hoje", "f.removido_em IS NULL", "sim_nao")),
        "conta", "f.id", busca=("f.usuario", "f.nome"), empresa="u.empresa_id",
        filtros=(_situacao("f.removido_em", "Valem hoje", "Antigos"),)),
    Secao(
        "bancos", "Bancos conectados", "banco", "Dados das empresas", "conexoes c JOIN empresas e ON e.id = c.empresa_id", "c.id",
        (Coluna("empresa", "Empresa", "e.nome"), Coluna("tipo", "Tipo", "c.tipo"), Coluna("conectada_em", "Conectado em", "c.conectada_em", "data"),
         Coluna("desconectada_em", "Desconectado em", "c.desconectada_em", "data")),
        "-conectada_em", "c.id", empresa="c.empresa_id",
        filtros=(_situacao("c.desconectada_em", "Conectados", "Desconectados"),)),
)}


def _secao(nome):
    if nome not in SECOES:
        raise NaoExiste("Essa seção não existe.")
    return SECOES[nome]


def _numero(texto):
    try:
        return int(texto)
    except ValueError:
        raise NaoExiste("Esse registro não existe.") from None


def _chave_certa(secao, registro):
    """A chave no tipo da coluna, para o banco usar o indice."""
    return registro if secao.chave in ("u.nome", "a.email") else _numero(registro)


def _para_a_tela(secao, coluna, valor):
    if isinstance(valor, datetime):
        return valor.isoformat()
    return TIPOS[valor].nome_na_tela if (secao.nome, coluna.nome) == ("bancos", "tipo") else valor


def _linhas(conexao, secao, resto, valores):
    escolhidas = ", ".join(coluna.sql for coluna in secao.colunas)
    lidas = conexao.execute(f"SELECT {secao.chave or 'NULL'}, {escolhidas} FROM {secao.origem} {resto}", valores).fetchall()
    return [{"id": None if chave is None else str(chave),
             **{coluna.nome: _para_a_tela(secao, coluna, valor) for coluna, valor in zip(secao.colunas, linha)}}
            for chave, *linha in lidas]


def _condicoes(secao, busca, filtros):
    """(condicao, valores): cada palavra da busca precisa aparecer em alguma das colunas."""
    condicoes, valores = ["true"], []
    for palavra in busca.split() if secao.busca else ():
        for especial in "\\%_":
            palavra = palavra.replace(especial, f"\\{especial}")
        condicoes.append("(" + " OR ".join(f"{coluna} ILIKE %s" for coluna in secao.busca) + ")")
        valores += [f"%{palavra}%"] * len(secao.busca)
    for filtro in secao.filtros:
        if escolha := filtros.get(filtro.nome):
            if escolha not in filtro.opcoes:
                raise NaoExiste("Esse filtro não existe.")
            condicoes.append(filtro.opcoes[escolha][1])
    if secao.empresa and filtros.get("empresa"):
        condicoes.append(f"{secao.empresa} = %s")
        valores.append(_numero(filtros["empresa"]))
    return " AND ".join(condicoes), valores


def _ordem(secao, pedida):
    pedida = pedida or secao.ordem
    coluna = next((c for c in secao.colunas if c.nome == pedida.removeprefix("-")), None)
    if not coluna:
        raise NaoExiste("Essa coluna não existe.")
    sentido = "DESC" if pedida.startswith("-") else "ASC"
    return f"ORDER BY {coluna.sql} {sentido} NULLS LAST, {secao.desempate} {sentido}"


def listar(nome, busca="", filtros=None, ordem="", pagina=1):
    """Uma pagina de registros, quantos ha no total com essa busca e, se da para filtrar por elas, as empresas."""
    secao = _secao(nome)
    condicao, valores = _condicoes(secao, busca, filtros or {})
    ordem = _ordem(secao, ordem)
    with armazem.conexao() as conexao:
        total = conexao.execute(f"SELECT count(*) FROM {secao.origem} WHERE {condicao}", valores).fetchone()[0]
        linhas = _linhas(conexao, secao, f"WHERE {condicao} {ordem} LIMIT %s OFFSET %s",
                         [*valores, POR_PAGINA, (pagina - 1) * POR_PAGINA])
    return {"linhas": linhas, "total": total, "por_pagina": POR_PAGINA,
            "empresas": empresas_para_escolher() if secao.empresa else []}


def empresas_para_escolher(so_ativas=False):
    with armazem.conexao() as conexao:
        lista = conexao.execute("SELECT id, nome FROM empresas WHERE desativada_em IS NULL OR NOT %s ORDER BY nome", (so_ativas,)).fetchall()
    return [{"id": numero, "nome": nome} for numero, nome in lista]


def totais():
    """Quantos registros ha em cada secao. So a pagina de inicio mostra."""
    with armazem.conexao() as conexao:
        return {secao.nome: conexao.execute(f"SELECT count(*) FROM {secao.origem}").fetchone()[0] for secao in SECOES.values()}


def secoes_para_a_tela():
    """Como a tela desenha o menu e as listas. Nao le o banco."""
    return [{
        "nome": secao.nome, "rotulo": secao.rotulo, "um": secao.um, "grupo": secao.grupo,
        "colunas": [{"nome": c.nome, "rotulo": c.rotulo, "tipo": c.tipo} for c in secao.colunas],
        "filtros": [{"nome": f.nome, "rotulo": f.rotulo, "opcoes": [[valor, rotulo] for valor, (rotulo, _) in f.opcoes.items()]}
                    for f in secao.filtros],
        "ordem": secao.ordem, "busca": bool(secao.busca), "por_empresa": bool(secao.empresa), "abre": bool(secao.chave),
        "cria": secao.cria, "acoes": [[acao, rotulo] for acao, rotulo in secao.acoes.items()],
    } for secao in SECOES.values()]


def _historico_dos_papeis(conta):
    with armazem.conexao() as conexao:
        linhas = conexao.execute("SELECT papel, concedido_em, revogado_em FROM papeis WHERE lower(usuario) = %s ORDER BY id",
                                 (conta,)).fetchall()
    return [{"papel": papel, "de": de.isoformat(), "ate": ate and ate.isoformat()} for papel, de, ate in linhas]


def abrir(nome, registro):
    """Tudo o que o formulario de um registro mostra."""
    secao = _secao(nome)
    if not secao.chave:
        raise NaoExiste("Esse registro não abre.")
    with armazem.conexao() as conexao:
        linhas = _linhas(conexao, secao, f"WHERE {secao.chave} = %s", (_chave_certa(secao, registro),))
    if not linhas:
        raise NaoExiste("Esse registro não existe.")
    if nome == "contas":
        return {**linhas[0], "papeis": _historico_dos_papeis(registro), "senha_provisoria": usuarios.senha_provisoria(registro)}
    if nome == "empresas":
        return {**linhas[0], **memoria.nucleo_da_empresa(_numero(registro))}
    return linhas[0]


def _apelido(texto):
    """O nome de exibicao arrumado; vazio e "sem nome"."""
    texto = " ".join(texto.split())
    if len(texto) > usuarios.MAXIMO_DO_APELIDO:
        raise usuarios.ContaRecusada(f"O nome pode ter até {usuarios.MAXIMO_DO_APELIDO} caracteres.")
    return texto or None


def criar_conta(quem, email, empresa):
    """Cria a conta Empresa de uma empresa (as de funcionario, so ela cria). Devolve a senha provisoria."""
    email = usuarios.nome_padrao(email)
    usuarios.validar_email(email)
    nova = secrets.token_urlsafe(12)
    gestao.chamar("admin_criar_conta", email, usuarios.hash_da_senha(nova), empresa, quem=quem)
    return nova


def salvar_conta(quem, alvo, nome, email, papel_empresa, ativa):
    """Grava o formulario da conta de uma vez. Devolve o e-mail depois da mudanca."""
    email = usuarios.nome_padrao(email)
    if email != alvo:  # as contas antigas, sem e-mail, continuam valendo
        usuarios.validar_email(email)
    gestao.chamar("admin_salvar_conta", alvo, _apelido(nome), email, papel_empresa, ativa, quem=quem)
    armazem.esquecer_contas_do_windows()
    return email


def gerar_senha(quem, alvo):
    """Uma senha provisoria, mostrada uma vez: a pessoa entra com ela e cria a propria."""
    nova = secrets.token_urlsafe(12)
    gestao.chamar("admin_gerar_senha", alvo, usuarios.hash_da_senha(nova), quem=quem)
    return nova


def apagar_conta(quem, alvo, confirmacao):
    """Apaga para sempre a conta, a memoria e os papeis dela."""
    if usuarios.nome_padrao(confirmacao) != alvo:
        raise usuarios.ContaRecusada(usuarios.CONFIRME_O_EMAIL)
    gestao.chamar("admin_apagar_conta", alvo, quem=quem)
    armazem.esquecer_contas_do_windows()


def salvar_empresa(quem, numero, nome, ativa, alma="", anotacoes=""):
    """Cria (sem numero) ou muda uma empresa. Devolve o numero dela."""
    nome = " ".join(nome.split())
    if not 1 <= len(nome) <= gestao.MAXIMO_DO_TEXTO or nome.isdigit():  # no PC, um numero e o da empresa
        raise usuarios.ContaRecusada(f"O nome da empresa precisa de 1 a {gestao.MAXIMO_DO_TEXTO} letras, e não pode ser só número.")
    if numero:
        textos = {"alma": alma, "anotacoes": anotacoes}
        for qual, texto in textos.items():  # antes de gravar qualquer coisa
            memoria.conferir_texto(qual, texto)
    numero_certo = gestao.chamar("admin_salvar_empresa", numero, nome, ativa, quem=quem)
    if numero:
        for qual, texto in textos.items():
            memoria.mudar_texto(qual, texto, numero)
    return numero_certo


def convidar(quem, empresa):
    """O codigo com que a empresa cria a conta dela (mostrado uma vez so)."""
    codigo = secrets.token_urlsafe(9)
    gestao.chamar("admin_criar_convite", usuarios.hash_do_convite(codigo), gestao.DIAS_DO_CONVITE, empresa, quem=quem)
    return codigo


def salvar_memoria(numero, conta, tipo, texto):
    """Inclui (sem numero) ou troca uma memoria; a antiga vai para as esquecidas. Devolve o que mudou."""
    if numero:
        conta = abrir("memorias", str(numero))["conta"]
    conta = usuarios.nome_padrao(conta)
    if usuarios.hash_guardado(conta) is None:
        raise usuarios.ContaRecusada(usuarios.SEM_CONTA)
    with armazem.como(conta):
        return memoria.mudar_item("trocar" if numero else "incluir", numero, tipo, texto)


def _esquecer(numeros):
    with armazem.conexao() as conexao:
        return conexao.execute("UPDATE lembrancas SET esquecida_em = now() WHERE id = ANY(%s) AND esquecida_em IS NULL",
                               (numeros,)).rowcount


def agir(quem, nome, acao, registros):
    """Faz a acao em varios registros. Devolve quantos mudaram."""
    secao = _secao(nome)
    if acao not in secao.acoes:
        raise NaoExiste("Essa ação não existe.")
    registros = [_chave_certa(secao, registro) for registro in registros]
    if nome == "contas":
        return gestao.chamar("admin_agir_nas_contas", registros, acao, quem=quem)
    if nome == "empresas":
        return gestao.chamar("admin_ativar_empresas", registros, acao == "ativar", quem=quem)
    return _esquecer(registros)


def contas_da_empresa(numero):
    with armazem.conexao() as conexao:
        return [nome for (nome,) in conexao.execute("SELECT nome FROM usuarios WHERE empresa_id = %s", (numero,))]
