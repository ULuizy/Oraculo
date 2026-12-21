"""Tudo o que fala com o BANCO DE DADOS (PostgreSQL) fica aqui.

O chat entra com um usuario que so le, e que nao enxerga senhas nem tokens.
Quem garante isso e o proprio PostgreSQL (veja scripts/preparar_banco.py).
"""

import psycopg

from app import config

NOME_BANCO = "homologacao"
MAXIMO_DE_LINHAS = 50
LIMITE_DESCRICAO = 12_000  # caracteres; acima disso, tabelas vizinhas ficam de fora

ERRO_DE_CONSULTA = psycopg.Error  # o chat nao precisa conhecer a biblioteca

# "tabela" a mais na lista, para perguntas sobre o proprio banco
CATALOGO = "estrutura_do_banco"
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
            host="localhost",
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
    """Descreve as tabelas pedidas e, se couber, as que elas referenciam."""
    catalogo = [DESCRICAO_DO_CATALOGO] if CATALOGO in nomes else []
    nomes = [nome for nome in nomes if nome != CATALOGO]
    if not nomes:
        return "\n".join(catalogo)
    vizinhas = sorted({destino for _, _, destino in _ligacoes(nomes)} - set(nomes))
    todas = [*nomes, *vizinhas]
    colunas = _colunas(todas)
    apontam = {(tabela, coluna): destino for tabela, coluna, destino in _ligacoes(todas)}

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
        if tabela in vizinhas and len("\n".join(textos + [texto])) > LIMITE_DESCRICAO:
            continue
        textos.append(texto)
    return "\n".join(textos)


def consultar(sql):
    """Executa UMA consulta de leitura.

    Devolve (colunas, linhas, cortado). "cortado" e True quando havia mais
    linhas do que o limite, para ninguem achar que viu o resultado inteiro.
    """
    with conectar() as conexao:
        conexao.read_only = True
        # prepare=True faz o PostgreSQL recusar dois comandos no mesmo texto
        cursor = conexao.execute(sql, prepare=True)
        linhas = cursor.fetchmany(MAXIMO_DE_LINHAS + 1)  # uma a mais, para saber
        colunas = [c.name for c in cursor.description]
    return colunas, linhas[:MAXIMO_DE_LINHAS], len(linhas) > MAXIMO_DE_LINHAS
