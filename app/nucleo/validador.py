"""O validador de leitura: so deixa passar UMA consulta que le, e so o que e permitido.

Ele entende o SQL (biblioteca sqlglot) em vez de procurar palavras proibidas. O que nao
reconhece, recusa. O que roda no banco e o texto refeito a partir do que ele entendeu:
assim nada passa por ele de um jeito e chega ao PostgreSQL de outro.
"""

import logging

import psycopg
import sqlglot
from sqlglot import exp

DIALETO = "postgres"
logging.getLogger("sqlglot").setLevel(logging.ERROR)  # o que ele nao entende ja vira recusa
# funcoes que a biblioteca nao conhece pelo nome; qualquer outra e recusada, porque ha
# funcoes que leem arquivos, rodam outro SQL escondido num texto ou mudam a sessao
FUNCOES_LIBERADAS = {
    "age", "unaccent", "jsonb_agg", "json_agg", "jsonb_build_object", "json_build_object",
    "bool_and", "bool_or", "date_bin", "justify_days", "justify_hours", "justify_interval",
    "make_date", "make_timestamp", "btrim", "ltrim", "rtrim", "quote_literal", "to_number",
    "regexp_match", "regexp_matches", "regexp_split_to_array", "regexp_split_to_table",
    "string_to_array", "array_to_string", "array_length", "cardinality", "overlay", "strpos",
    "num_nonnulls", "num_nulls", "isfinite", "div", "mod", "trunc", "similarity",
    "to_json", "row_to_json", "row",
}
CATALOGO = "information_schema"
TABELAS_DO_CATALOGO = {"tables", "columns"}
PROIBIDO = (exp.DML, exp.DDL, exp.Command, exp.Create, exp.Drop, exp.Alter, exp.Copy, exp.Into,
            exp.Lock, exp.Placeholder, exp.Parameter, exp.Operator, exp.TableSample,
            exp.ByteString, exp.UnicodeString)  # E'...' e U&'...': escapes que cada um le de um jeito
MAXIMO_DO_NOME = 63  # o PostgreSQL corta o resto: um nome comprido viraria o de outra tabela


class ConsultaRecusada(psycopg.Error):
    """O motivo vai para o modelo, que tenta escrever de outro jeito."""


def nome_de(identificador):
    """Como o PostgreSQL entende o nome: sem aspas, tudo minusculo."""
    return identificador.name if identificador.args.get("quoted") else identificador.name.lower()


def escrever(arvore):
    return arvore.sql(dialect=DIALETO, comments=False)


def _entender(sql):
    try:
        comandos = [comando for comando in sqlglot.parse(sql, read=DIALETO)
                    if comando and not isinstance(comando, exp.Semicolon)]  # so um comentario depois do ";"
    except sqlglot.errors.SqlglotError as erro:
        raise ConsultaRecusada("Não entendi esse SQL. Escreva um SELECT simples.") from erro
    if len(comandos) != 1:
        raise ConsultaRecusada("Escreva um comando só.")
    if not isinstance(comandos[0], exp.Query):
        raise ConsultaRecusada("Só é permitido consultar (SELECT).")
    return comandos[0]


def validar(sql, permitidas, existentes=()):
    """Devolve a consulta entendida (uma arvore), ou levanta ConsultaRecusada.

    "permitidas": tabelas que a pessoa pode ler. "existentes": todas as do banco, para um WITH
    nao se passar por uma tabela de verdade.
    """
    arvore = _entender(sql)
    ctes = _ctes(arvore, {*permitidas, *existentes})
    for no in arvore.walk():
        if isinstance(no, PROIBIDO):
            raise ConsultaRecusada("Só é permitido consultar (SELECT) simples, sem alterar nem travar nada.")
        if isinstance(no, exp.Identifier) and len(no.name.encode()) > MAXIMO_DO_NOME:
            raise ConsultaRecusada("Use nomes mais curtos.")
        if isinstance(no, exp.Anonymous) and no.name.lower() not in FUNCOES_LIBERADAS:
            raise ConsultaRecusada(f"A função {no.name.lower()} não é permitida.")
        if isinstance(no, exp.Dot) and isinstance(no.expression, exp.Func):
            raise ConsultaRecusada("Chame a função sem o nome do esquema.")
        if isinstance(no, exp.Table):
            _conferir_tabela(no, permitidas, ctes)
    return arvore


def _ctes(arvore, reais):
    nomes = set()
    for cte in arvore.find_all(exp.CTE):
        nome = nome_de(cte.args["alias"].this)
        if not isinstance(cte.this, exp.Query):
            raise ConsultaRecusada("Só é permitido consultar (SELECT), também dentro do WITH.")
        if nome in reais or nome.startswith("pg_"):
            raise ConsultaRecusada(f'Dê outro nome ao WITH "{nome}": já existe uma tabela assim.')
        nomes.add(nome)
    return nomes


def _conferir_tabela(tabela, permitidas, ctes):
    # generate_series e parecidas: o nome da funcao ja foi conferido
    if isinstance(tabela.this, exp.Func) and not tabela.args.get("db"):
        return
    if not isinstance(tabela.this, exp.Identifier) or tabela.catalog:
        raise ConsultaRecusada("Use só tabelas do banco da empresa.")
    nome = nome_de(tabela.this)
    esquema = nome_de(tabela.args["db"]) if tabela.args.get("db") else ""
    if esquema == CATALOGO and nome in TABELAS_DO_CATALOGO:
        return
    if esquema in ("", "public") and nome in permitidas or not esquema and nome in ctes:
        return
    raise ConsultaRecusada(f"A tabela {nome} não existe ou não está liberada para esta pessoa.")


def _e_do_catalogo(tabela):
    return bool(tabela.args.get("db")) and nome_de(tabela.args["db"]) == CATALOGO


def _tabelas_de(arvore, nomes):
    """As citacoes, na consulta, das tabelas com esses nomes."""
    return [tabela for tabela in arvore.find_all(exp.Table)
            if isinstance(tabela.this, exp.Identifier) and nome_de(tabela.this) in nomes
            and not _e_do_catalogo(tabela)]


def cobrir(arvore, fontes):
    """Troca cada tabela pelo pedaco dela que a pessoa pode ver ("fontes": {tabela: SELECT})."""
    colocadas = set()
    for tabela in _tabelas_de(arvore, fontes):
        if any(valor for chave, valor in tabela.args.items() if chave not in ("this", "db", "alias")):
            raise ConsultaRecusada("Escreva a tabela de um jeito mais simples no FROM.")
        apelido = tabela.args.get("alias") or exp.TableAlias(this=tabela.this.copy())
        fonte = sqlglot.parse_one(fontes[nome_de(tabela.this)], read=DIALETO)
        colocadas.update(map(id, fonte.find_all(exp.Table)))
        tabela.replace(exp.Subquery(this=fonte, alias=apelido.copy()))
    # confere o proprio trabalho: nenhuma tabela pode ter ficado inteira
    if any(id(tabela) not in colocadas for tabela in _tabelas_de(arvore, fontes)):
        raise ConsultaRecusada("Não consegui aplicar os filtros nessa consulta. Escreva mais simples.")
    return arvore
