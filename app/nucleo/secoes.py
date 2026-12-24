"""As listas e as fichas da administracao, no estilo do admin do Django.

Cada Secao faz o papel de um ModelAdmin: diz as colunas, a busca, os filtros, a ordem e as acoes. O SQL sai
so daqui: o pedido escolhe nomes que ja existem, e os valores vao sempre como parametro. Nunca aparecem o
hash da senha, o codigo de um convite, o token de uma IA nem o endereco do banco de uma empresa.
"""

from datetime import datetime
from typing import NamedTuple

from app.nucleo import armazem
from app.nucleo.conectores import TIPOS
from app.nucleo.provedores import PROVEDORES

POR_PAGINA = 50
VALORES_NO_RESUMO = 5  # de um filtro, na lista; a ficha mostra todos
TEM_PAPEL = "EXISTS (SELECT 1 FROM papeis p WHERE lower(p.usuario) = u.nome AND p.papel = 'empresa' AND p.revogado_em IS NULL)"
TEM_BANCO = "EXISTS (SELECT 1 FROM conexoes c WHERE c.empresa_id = e.id AND c.desconectada_em IS NULL)"
HISTORICO_DOS_PAPEIS = (
    "(SELECT coalesce(jsonb_agg(jsonb_build_object('papel', p.papel, 'de', p.concedido_em, 'ate', p.revogado_em) ORDER BY p.id), '[]') "
    "FROM papeis p WHERE lower(p.usuario) = u.nome)")
VALORES_EM_RESUMO = (
    f"array_to_string(f.valores[1:{VALORES_NO_RESUMO}], ', ') || CASE WHEN cardinality(f.valores) > {VALORES_NO_RESUMO} "
    f"THEN ' e mais ' || cardinality(f.valores) - {VALORES_NO_RESUMO} ELSE '' END")
REGRAS = "(SELECT string_agg(r.key || ': ' || coalesce(r.value, 'livre'), ', ' ORDER BY r.key) FROM jsonb_each_text(f.regras) r)"
REGRAS_EM_RESUMO = (
    "(SELECT CASE WHEN count(*) > 1 THEN count(*) || ' regras' ELSE min(r.key || ': ' || coalesce(r.value, 'livre')) END "
    "FROM jsonb_each_text(f.regras) r)")


class NaoExiste(Exception):
    """Secao, acao, filtro ou registro que nao existe."""


class Coluna(NamedTuple):
    nome: str
    rotulo: str
    sql: str
    tipo: str = "texto"  # texto, numero, data ou sim_nao
    vazia: bool = False  # pode vir sem valor: esses ficam no fim, em qualquer ordem


class Filtro(NamedTuple):
    nome: str
    rotulo: str
    opcoes: dict  # valor -> (rotulo, condicao)


class Secao(NamedTuple):
    nome: str
    rotulo: str
    um: str  # o nome de um registro so
    grupo: str
    origem: str  # as ligacoes sao LEFT JOIN pela chave: ao contar, o PostgreSQL pula as que nao usa
    chave: str
    colunas: tuple
    ordem: str  # a coluna de sempre; "-" na frente: do maior para o menor
    desempate: str
    busca: tuple = ()
    filtros: tuple = ()
    empresa: str = ""  # a coluna com o numero da empresa, para filtrar por ela
    detalhes: tuple = ()  # so a ficha le; com o nome de uma coluna da lista, fica no lugar dela
    acoes: dict = {}
    cria: bool = False


def _situacao(coluna, sim="Ativas", nao="Desativadas"):
    return Filtro("situacao", "Situação", {"sim": (sim, f"{coluna} IS NULL"), "nao": (nao, f"{coluna} IS NOT NULL")})


SECOES = {secao.nome: secao for secao in (
    Secao(
        "contas", "Contas", "conta", "Contas e acesso",
        "usuarios u LEFT JOIN empresas e ON e.id = u.empresa_id", "u.nome",
        (Coluna("usuario", "E-mail", "u.nome"), Coluna("nome", "Nome", "u.apelido", vazia=True), Coluna("empresa", "Empresa", "e.nome", vazia=True),
         Coluna("papel_empresa", "Conta Empresa", TEM_PAPEL, "sim_nao"), Coluna("ve_tudo", "Vê tudo", "u.ve_tudo", "sim_nao"),
         Coluna("memorias", "Memórias", "(SELECT count(*) FROM lembrancas l WHERE l.usuario = u.nome AND l.esquecida_em IS NULL)", "numero"),
         Coluna("criada_em", "Criada em", "u.criado_em", "data"), Coluna("ativa", "Ativa", "u.desativado_em IS NULL", "sim_nao")),
        "usuario", "u.nome", busca=("u.nome", "u.apelido"), empresa="u.empresa_id", cria=True,
        detalhes=(Coluna("senha_provisoria", "Senha provisória", "u.senha_provisoria", "sim_nao"), Coluna("papeis", "Papéis", HISTORICO_DOS_PAPEIS)),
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
        "convites", "Convites", "convite", "Contas e acesso", "convites c LEFT JOIN empresas e ON e.id = c.empresa_id", "c.id",
        (Coluna("empresa", "Empresa", "e.nome", vazia=True), Coluna("cria", "Cria", "CASE WHEN c.para_empresa THEN 'Conta Empresa' ELSE 'Funcionário' END"),
         Coluna("situacao", "Situação", "CASE WHEN c.usado_em IS NOT NULL THEN 'Usado' WHEN c.expira_em <= now() THEN 'Vencido' ELSE 'Válido' END"),
         Coluna("expira_em", "Vence em", "c.expira_em", "data"), Coluna("usado_por", "Usado por", "c.usado_por", vazia=True),
         Coluna("usado_em", "Usado em", "c.usado_em", "data", vazia=True)),
        "-expira_em", "c.id", busca=("c.usado_por",), empresa="c.empresa_id", cria=True,
        filtros=(Filtro("situacao", "Situação", {
            "valido": ("Válidos", "c.usado_em IS NULL AND c.expira_em > now()"), "usado": ("Usados", "c.usado_em IS NOT NULL"),
            "vencido": ("Vencidos", "c.usado_em IS NULL AND c.expira_em <= now()")}),)),
    Secao(
        "administradores", "Administradores", "administrador", "Contas e acesso", "administradores a", "a.email",
        (Coluna("email", "E-mail", "a.email"), Coluna("nome", "Nome", "a.nome", vazia=True), Coluna("criado_em", "Criado em", "a.criado_em", "data"),
         Coluna("ativo", "Ativo", "a.desativado_em IS NULL", "sim_nao")),
        "email", "a.email", busca=("a.email",)),
    Secao(
        "memorias", "Memórias", "memória", "Conversas", "lembrancas l LEFT JOIN usuarios u ON u.nome = l.usuario", "l.id",
        (Coluna("texto", "Texto", "l.texto"), Coluna("conta", "Conta", "l.usuario"), Coluna("tipo", "Tipo", "l.tipo"),
         Coluna("criada_em", "Guardada em", "l.criada_em", "data"), Coluna("esquecida_em", "Esquecida em", "l.esquecida_em", "data", vazia=True)),
        "-criada_em", "l.id", busca=("l.texto", "l.usuario"), empresa="u.empresa_id", cria=True,
        filtros=(_situacao("l.esquecida_em", "Guardadas", "Esquecidas"),
                 Filtro("tipo", "Tipo", {"fato": ("Fato", "l.tipo = 'fato'"), "jeito": ("Jeito", "l.tipo = 'jeito'")})),
        acoes={"esquecer": "Esquecer as memórias escolhidas"}),
    Secao(
        "filtros", "Filtros dos funcionários", "filtro", "Dados das empresas",
        "filtros_da_pessoa f LEFT JOIN usuarios u ON u.nome = f.usuario LEFT JOIN empresas e ON e.id = u.empresa_id", "f.id",
        (Coluna("nome", "Filtro", "f.nome"), Coluna("conta", "Conta", "f.usuario"), Coluna("empresa", "Empresa", "e.nome", vazia=True),
         Coluna("valores", "Valores", VALORES_EM_RESUMO),
         Coluna("regras", "Onde se aplica", REGRAS_EM_RESUMO),
         Coluna("criado_em", "Criado em", "f.criado_em", "data"), Coluna("ativo", "Vale hoje", "f.removido_em IS NULL", "sim_nao")),
        "conta", "f.id", busca=("f.usuario", "f.nome"), empresa="u.empresa_id",
        detalhes=(Coluna("valores", "Valores", "array_to_string(f.valores, ', ')"), Coluna("regras", "Onde se aplica", REGRAS)),
        filtros=(_situacao("f.removido_em", "Valem hoje", "Antigos"),)),
    Secao(
        "bancos", "Bancos conectados", "banco", "Dados das empresas", "conexoes c LEFT JOIN empresas e ON e.id = c.empresa_id", "c.id",
        (Coluna("empresa", "Empresa", "e.nome"), Coluna("tipo", "Tipo", "c.tipo"), Coluna("conectada_em", "Conectado em", "c.conectada_em", "data"),
         Coluna("desconectada_em", "Desconectado em", "c.desconectada_em", "data", vazia=True)),
        "-conectada_em", "c.id", empresa="c.empresa_id",
        filtros=(_situacao("c.desconectada_em", "Conectados", "Desconectados"),)),
    Secao(
        "inteligencias", "IAs na nuvem", "IA", "Dados das empresas", "inteligencias i LEFT JOIN empresas e ON e.id = i.empresa_id", "i.empresa_id",
        (Coluna("empresa", "Empresa", "e.nome"), Coluna("provedor", "Provedor", "i.provedor"), Coluna("modelo", "Modelo", "i.modelo"),
         Coluna("conectada_em", "Escolhida em", "i.conectada_em", "data")),
        "-conectada_em", "i.empresa_id", empresa="i.empresa_id"),
)}


def _numero(texto):
    try:
        return int(texto)
    except ValueError:
        raise NaoExiste("Essa empresa não existe.") from None


def _para_a_tela(secao, coluna, valor):
    if isinstance(valor, datetime):
        return valor.isoformat()
    if (secao.nome, coluna.nome) == ("bancos", "tipo"):
        return TIPOS[valor].nome_na_tela
    return PROVEDORES[valor].nome if coluna.nome == "provedor" else valor


def _ler(conexao, secao, colunas, resto, valores):
    escolhidas = ", ".join(coluna.sql for coluna in colunas)
    lidas = conexao.execute(f"SELECT {secao.chave}, {escolhidas} FROM {secao.origem} {resto}", valores).fetchall()
    return [{"id": str(chave),
             **{coluna.nome: _para_a_tela(secao, coluna, valor) for coluna, valor in zip(colunas, linha)}}
            for chave, *linha in lidas]


def _condicoes(secao, busca, filtros):
    """(condicao, valores): cada palavra da busca precisa aparecer em alguma das colunas."""
    condicoes, valores = ["true"], []
    for palavra in busca.split() if secao.busca else ():
        for especial in "\\%_":
            palavra = palavra.replace(especial, f"\\{especial}")
        condicoes.append("(" + " OR ".join(f"{coluna} ILIKE %s" for coluna in secao.busca) + ")")
        valores += [f"%{palavra}%"] * len(secao.busca)
    opcoes = {filtro.nome: filtro.opcoes for filtro in secao.filtros}
    for nome, escolha in filtros.items():
        if nome == "empresa" and secao.empresa:
            condicoes.append(f"{secao.empresa} = %s")
            valores.append(_numero(escolha))
        elif escolha in opcoes.get(nome, ()):
            condicoes.append(opcoes[nome][escolha][1])
        else:  # ignorar mostraria tudo como se estivesse filtrado
            raise NaoExiste("Esse filtro não existe.")
    return " AND ".join(condicoes), valores


def _ordem(secao, pedida):
    pedida = pedida or secao.ordem
    coluna = next((c for c in secao.colunas if c.nome == pedida.removeprefix("-")), None)
    if not coluna:
        raise NaoExiste("Essa coluna não existe.")
    sentido = "DESC" if pedida.startswith("-") else "ASC"
    vazios = " NULLS LAST" if coluna.vazia else ""  # so onde precisa: com ele, o DESC nao usa o indice
    return f"ORDER BY {coluna.sql} {sentido}{vazios}, {secao.desempate} {sentido}"


def _total(conexao, secao, condicao, valores, antes, lidas):
    """Quantos registros ha. Na ultima pagina da para saber sem perguntar ao banco."""
    if 0 < lidas < POR_PAGINA or not (antes or lidas):
        return antes + lidas
    return conexao.execute(f"SELECT count(*) FROM {secao.origem} WHERE {condicao}", valores).fetchone()[0]


def listar(nome, busca="", filtros=None, ordem="", pagina=1):
    """Uma pagina de registros e quantos ha no total com essa busca. Filtrada por empresa, vem o nome dela."""
    secao, filtros = SECOES[nome], filtros or {}
    condicao, valores = _condicoes(secao, busca, filtros)
    antes = (pagina - 1) * POR_PAGINA
    resto = f"WHERE {condicao} {_ordem(secao, ordem)} LIMIT %s OFFSET %s"
    with armazem.conexao() as conexao:
        linhas = _ler(conexao, secao, secao.colunas, resto, [*valores, POR_PAGINA, antes])
        resposta = {"linhas": linhas, "por_pagina": POR_PAGINA,
                    "total": _total(conexao, secao, condicao, valores, antes, len(linhas))}
        if "empresa" in filtros:
            achada = conexao.execute("SELECT nome FROM empresas WHERE id = %s", (_numero(filtros["empresa"]),)).fetchone()
            resposta["empresa"] = achada and achada[0]
    return resposta


def abrir(nome, registro):
    """A ficha de um registro, numa consulta so."""
    secao = SECOES[nome]
    colunas = {coluna.nome: coluna for coluna in (*secao.colunas, *secao.detalhes)}.values()
    with armazem.conexao() as conexao:
        linhas = _ler(conexao, secao, colunas, f"WHERE {secao.chave} = %s", (registro,))
    if not linhas:
        raise NaoExiste("Esse registro não existe.")
    return linhas[0]


def conferir_acao(nome, acao):
    if acao not in SECOES[nome].acoes:
        raise NaoExiste("Essa ação não existe.")


def empresas_para_escolher(so_ativas):
    with armazem.conexao() as conexao:
        lista = conexao.execute("SELECT id, nome FROM empresas WHERE desativada_em IS NULL OR NOT %s ORDER BY nome", (so_ativas,)).fetchall()
    return [{"id": numero, "nome": nome} for numero, nome in lista]


def totais():
    """Quantos registros ha em cada secao, numa consulta so. So a pagina de inicio mostra."""
    contagens = ", ".join(f"(SELECT count(*) FROM {secao.origem})" for secao in SECOES.values())
    with armazem.conexao() as conexao:
        return dict(zip(SECOES, conexao.execute(f"SELECT {contagens}").fetchone()))


def para_a_tela():
    """Como a tela desenha o menu e as listas. Nao le o banco."""
    return [{
        "nome": secao.nome, "rotulo": secao.rotulo, "um": secao.um, "grupo": secao.grupo,
        "colunas": [{"nome": c.nome, "rotulo": c.rotulo, "tipo": c.tipo} for c in secao.colunas],
        "filtros": [{"nome": f.nome, "rotulo": f.rotulo, "opcoes": [[valor, rotulo] for valor, (rotulo, _) in f.opcoes.items()]}
                    for f in secao.filtros],
        "ordem": secao.ordem, "busca": bool(secao.busca), "por_empresa": bool(secao.empresa),
        "cria": secao.cria, "acoes": [[acao, rotulo] for acao, rotulo in secao.acoes.items()],
    } for secao in SECOES.values()]
