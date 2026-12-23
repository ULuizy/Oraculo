"""Tudo o que fala com o BANCO DE DADOS (PostgreSQL) fica aqui.

O chat entra com um usuario que so le, e que nao enxerga senhas nem tokens.
Quem garante isso e o proprio PostgreSQL (veja scripts/preparar_banco.py).
"""

import re

import psycopg
from psycopg import sql as montar

from app import config

NOME_BANCO = "homologacao"
MAXIMO_DE_LINHAS = 50
LIMITE_DESCRICAO = 12_000  # caracteres; acima disso, tabelas vizinhas ficam de fora

ERRO_DE_CONSULTA = psycopg.Error  # o chat nao precisa conhecer a biblioteca

# "tabela" a mais na lista, para perguntas sobre o proprio banco
CATALOGO = "estrutura_do_banco"
# "FROM tabela apelido" e "JOIN tabela AS apelido", sem confundir palavra do SQL com apelido
TABELA_E_APELIDO = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:public\.)?(\w+)(?:\s+(?:AS\s+)?(?!(?:JOIN|LEFT|RIGHT|INNER|FULL"
    r"|CROSS|NATURAL|WHERE|ON|USING|GROUP|HAVING|ORDER|LIMIT|OFFSET|UNION|WINDOW)\b)(\w+))?",
    re.IGNORECASE,
)
DESCRICAO_DO_CATALOGO = """information_schema.tables(table_schema varchar, table_name varchar)
information_schema.columns(table_schema varchar, table_name varchar, column_name varchar, data_type varchar)
Nas duas, filtre sempre table_schema = 'public'."""

TIPOS_CURTOS = {
    "character varying": "varchar",
    "timestamp with time zone": "timestamptz",
    "double precision": "float",
}


class ErroBanco(Exception):
    """O banco nao pode ser aberto. A mensagem diz o que verificar."""


def conectar(nome_banco=None, usuario=config.USUARIO_LEITURA, senha="PG_SENHA_LEITURA"):
    """Abre uma conexao. "senha" e o NOME da variavel no arquivo .env."""
    try:
        return psycopg.connect(
            host=config.ESTE_PC,
            port=config.PG_PORTA,
            dbname=nome_banco or NOME_BANCO,
            user=usuario,
            password=config.ler_env().get(senha, ""),
            connect_timeout=5,
        )
    except psycopg.OperationalError as erro:
        raise ErroBanco(
            f"Não consegui abrir o banco {nome_banco or NOME_BANCO}. "
            "Ligue o PostgreSQL com o iniciar.bat."
        ) from erro


def _buscar(sql, parametros=None):
    with conectar() as conexao:
        conexao.read_only = True
        return conexao.execute(sql, parametros).fetchall()


def listar_tabelas():
    """Nomes das tabelas que o usuario do chat pode ler."""
    linhas = _buscar(
        "SELECT DISTINCT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' ORDER BY 1"
    )
    return [nome for (nome,) in linhas]


def _ligacoes(tabelas):
    """Chaves estrangeiras: (tabela, coluna, tabela_apontada)."""
    return _buscar(
        """SELECT origem.relname, a.attname, destino.relname
           FROM pg_constraint c
           JOIN pg_class origem ON origem.oid = c.conrelid
           JOIN pg_class destino ON destino.oid = c.confrelid
           JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
           WHERE c.contype = 'f' AND origem.relname = ANY(%s)""",
        (tabelas,),
    )


def _pontes(tabelas):
    """Outras tabelas que ligam duas ou mais das pedidas (ex.: muitos para muitos)."""
    linhas = _buscar(
        """SELECT origem.relname
           FROM pg_constraint c
           JOIN pg_class origem ON origem.oid = c.conrelid
           JOIN pg_class destino ON destino.oid = c.confrelid
           WHERE c.contype = 'f' AND destino.relname = ANY(%s)
           GROUP BY origem.relname HAVING count(DISTINCT destino.relname) > 1""",
        (tabelas,),
    )
    return [nome for (nome,) in linhas]


def _indices(tabelas):
    """{tabela: [colunas de cada indice]}, sem a chave primaria nem indices parciais."""
    indices = {}
    for tabela, colunas in _buscar(
        """SELECT t.relname, array_agg(a.attname::text ORDER BY k.posicao)
           FROM pg_index i
           JOIN pg_class t ON t.oid = i.indrelid
           JOIN pg_namespace n ON n.oid = t.relnamespace
           CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(numero, posicao)
           JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.numero
           WHERE n.nspname = 'public' AND t.relname = ANY(%s)
             AND NOT i.indisprimary AND i.indpred IS NULL
           GROUP BY t.relname, i.indexrelid
           ORDER BY 1, 2""",
        (tabelas,),
    ):
        indices.setdefault(tabela, []).append(tuple(colunas))
    return indices


def _colunas(tabelas):
    """{tabela: [(coluna, tipo)]}, so com o que o chat pode ler."""
    colunas = {}
    for tabela, coluna, tipo in _buscar(
        """SELECT table_name, column_name, data_type FROM information_schema.columns
           WHERE table_schema = 'public' AND table_name = ANY(%s)
           ORDER BY table_name, ordinal_position""",
        (tabelas,),
    ):
        colunas.setdefault(tabela, []).append((coluna, TIPOS_CURTOS.get(tipo, tipo)))
    return colunas


def descrever_tabelas(nomes):
    """Descreve as tabelas pedidas, com os indices, e, se couber, as vizinhas."""
    catalogo = [DESCRICAO_DO_CATALOGO] if CATALOGO in nomes else []
    nomes = [nome for nome in nomes if nome != CATALOGO]
    if not nomes:
        return "\n".join(catalogo)
    referenciadas = {destino for _, _, destino in _ligacoes(nomes)}
    vizinhas = sorted(referenciadas.union(_pontes(nomes)) - set(nomes))
    todas = [*nomes, *vizinhas]
    colunas = _colunas(todas)
    apontam = {(tabela, coluna): destino for tabela, coluna, destino in _ligacoes(todas)}
    indices = _indices(todas)

    textos = catalogo
    for tabela in todas:
        if tabela not in colunas:  # sem permissao de leitura
            continue
        campos = ", ".join(
            f"{coluna} {tipo}"
            + (f" -> {apontam[tabela, coluna]}.id" if (tabela, coluna) in apontam else "")
            for coluna, tipo in colunas[tabela]
        )
        texto = f"{tabela}({campos})"
        legiveis = {coluna for coluna, _ in colunas[tabela]}
        uteis = dict.fromkeys(  # sem repetidos, e so com colunas que o chat le
            f"({', '.join(indice)})"
            for indice in indices.get(tabela, []) if legiveis.issuperset(indice)
        )
        if uteis:
            texto += f" índices: {', '.join(uteis)}"
        if tabela in vizinhas and len("\n".join(textos + [texto])) > LIMITE_DESCRICAO:
            continue
        textos.append(texto)
    return "\n".join(textos)


def consultar(sql):
    """Executa UMA consulta de leitura. "*" traz so as colunas liberadas.

    Devolve (colunas, linhas, cortado). "cortado" e True quando havia mais
    linhas do que o limite, para ninguem achar que viu o resultado inteiro.
    """
    try:
        return _executar(sql)
    except psycopg.errors.InsufficientPrivilege:
        # "*" pede tambem as colunas bloqueadas, e o PostgreSQL recusa a consulta toda
        citadas = [t for t in listar_tabelas() if re.search(rf"\b{t}\b", sql, re.IGNORECASE)]
        colunas = _colunas(citadas)
    try:
        return _executar(_escrever_colunas(sql, colunas))
    except psycopg.errors.InsufficientPrivilege:  # "*" sem o nome da tabela
        return _executar(_cobrir_tabelas(sql, colunas))


def _executar(sql):
    # o limite vai na propria consulta: o PostgreSQL para cedo e so manda essas linhas
    sql = re.sub(r";\s*(--[^\n]*)?$", "", sql.strip())  # ";" no fim, com ou sem comentario
    limitada = f"SELECT * FROM (\n{sql}\n) AS consulta LIMIT {MAXIMO_DE_LINHAS + 1}"
    with conectar() as conexao:
        conexao.read_only = True
        # prepare=True faz o PostgreSQL recusar dois comandos no mesmo texto
        cursor = conexao.execute(limitada, prepare=True)
        linhas = cursor.fetchall()
        colunas = [c.name for c in cursor.description]
    return colunas, linhas[:MAXIMO_DE_LINHAS], len(linhas) > MAXIMO_DE_LINHAS


def _escrever_colunas(sql, colunas):
    """Troca "apelido.*" pelas colunas liberadas, sem mudar o resto da consulta.

    A tabela continua a mesma, entao indices e GROUP BY pela chave seguem valendo.
    """
    apelidos = {}
    for tabela, apelido in TABELA_E_APELIDO.findall(sql):
        apelidos[tabela] = apelidos[apelido or tabela] = tabela

    def escrever(achado):
        nome = achado[1]
        campos = colunas.get(apelidos.get(nome))
        return ", ".join(f'{nome}."{campo}"' for campo, _ in campos) if campos else achado[0]

    return re.sub(r"\b(\w+)\.\*", escrever, sql)


def _cobrir_tabelas(sql, colunas):
    """A mesma consulta, em que cada tabela citada so tem as colunas liberadas.

    Uma CTE com o nome da tabela passa na frente dela; as permissoes continuam
    valendo, e NOT MATERIALIZED deixa o PostgreSQL usar os indices normalmente.
    """
    partes = []
    for tabela, campos in colunas.items():
        parte = montar.SQL("{} AS NOT MATERIALIZED (SELECT {} FROM public.{})").format(
            montar.Identifier(tabela),
            montar.SQL(", ").join(montar.Identifier(campo) for campo, _ in campos),
            montar.Identifier(tabela),
        )
        partes.append(parte.as_string())
        sql = re.sub(rf"\bpublic\.(?={tabela}\b)", "", sql, flags=re.IGNORECASE)
    if not partes:  # tabela bloqueada: a recusa vale
        return sql
    inicio = re.match(r"\s*WITH\s+(RECURSIVE\s+)?", sql, re.IGNORECASE)
    if inicio:  # a consulta ja tem CTEs: as nossas vem antes
        return f"{inicio[0]}{', '.join(partes)}, {sql[inicio.end():]}"
    return f"WITH {', '.join(partes)} {sql}"
