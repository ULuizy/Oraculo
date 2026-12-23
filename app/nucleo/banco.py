"""Tudo o que fala com o BANCO DE DADOS (PostgreSQL) fica aqui.

Cada pessoa le pelo seu Acesso: o banco da empresa dela e os filtros que valem para ela. Uma
consulta passa por tres travas: o validador (so SELECT), a sessao somente leitura e o usuario do
banco, que nao tem permissao de escrever (veja scripts/preparar_banco.py).
"""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property

import psycopg
from psycopg import sql as montar

from app import config
from app.nucleo import filtros as regras
from app.nucleo import validador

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

# Colunas que o chat NUNCA le, em qualquer tabela. Na duvida, bloqueamos.
COLUNAS_BLOQUEADAS = re.compile(
    r"passw|senha|token|secret|segredo|api_?key|(^|_)key(_|$)"
    r"|chave_(api|secreta|privada|acesso|pix)|credential|credencia|private|privad"
    r"|refresh|webhook|(^|_)hash|pwd|cookie|(^|_)otp|authorization|certificad"
    r"|json|invoice_url|^cpf$|^rg$",
    re.IGNORECASE,
)
TIPOS_BLOQUEADOS = {"json", "jsonb"}  # campo livre: pode guardar qualquer coisa
# para o banco que nao foi preparado por nos: a sessao ja nasce sem poder escrever
SESSAO_DE_LEITURA = ("-c default_transaction_read_only=on -c statement_timeout=15000 "
                     "-c search_path=public -c timezone=America/Sao_Paulo")

TIPOS_CURTOS = {
    "character varying": "varchar",
    "timestamp with time zone": "timestamptz",
    "double precision": "float",
}


class ErroBanco(Exception):
    """O banco nao pode ser aberto. A mensagem diz o que verificar."""


def coluna_bloqueada(coluna, tipo):
    return tipo in TIPOS_BLOQUEADOS or bool(COLUNAS_BLOQUEADAS.search(coluna))


def conectar(nome_banco=None, usuario=config.USUARIO_LEITURA, senha="PG_SENHA_LEITURA",
             host=config.ESTE_PC, porta=config.PG_PORTA, opcoes=""):
    """Abre uma conexao. "senha" e o NOME da variavel no arquivo .env."""
    try:
        return psycopg.connect(
            host=host,
            port=porta,
            dbname=nome_banco or NOME_BANCO,
            user=usuario,
            password=config.ler_env().get(senha, ""),
            connect_timeout=5,
            options=opcoes,
            sslmode="prefer" if host == config.ESTE_PC else "require",  # fora do PC, so cifrado
        )
    except psycopg.OperationalError as erro:
        o_que_fazer = ("Ligue o PostgreSQL com o iniciar.bat." if host == config.ESTE_PC
                       else "Confira se ele está ligado e se a conexão da empresa está certa.")
        raise ErroBanco(f"Não consegui abrir o banco {nome_banco or NOME_BANCO}. {o_que_fazer}") from erro


@dataclass
class Acesso:
    """O que uma pessoa pode ler, e por onde. Vale por uma pergunta."""

    banco: str
    usuario: str = config.USUARIO_LEITURA
    senha: str = "PG_SENHA_LEITURA"
    host: str = config.ESTE_PC
    porta: int = config.PG_PORTA
    filtros: tuple = ()
    restricoes: tuple = ()  # os filtros da pessoa, em texto, para avisar que ela ve so uma parte
    bloqueio: str = ""  # por que a pessoa nao ve dado nenhum, em texto para ela (vazio: ve)
    cobrir: bool = False  # o banco nao foi preparado por nos: aqui escondemos as colunas de senha

    def conectar(self):
        if not self.banco:  # empresa sem banco: nunca cair no da casa, que e o padrao de conectar
            raise ErroBanco(self.bloqueio)
        return conectar(self.banco, self.usuario, self.senha, self.host, self.porta, SESSAO_DE_LEITURA)

    def buscar(self, sql, parametros=None):
        with self.conectar() as conexao:
            conexao.read_only = True
            return conexao.execute(sql, parametros).fetchall()

    @cached_property
    def existentes(self):
        """Todas as tabelas do banco, inclusive as que o chat nao le."""
        return {nome for (nome,) in self.buscar(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'f', 'p')")}

    @cached_property
    def _todas_as_colunas(self):
        colunas = {}
        for tabela, coluna, tipo in self.buscar(
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = 'public' ORDER BY table_name, ordinal_position"):
            if not (self.cobrir and coluna_bloqueada(coluna, tipo)):
                colunas.setdefault(tabela, []).append((coluna, TIPOS_CURTOS.get(tipo, tipo)))
        return colunas

    @cached_property
    def fontes(self):
        """{tabela: SELECT com o pedaco permitido}. Vazio quando a pessoa le as tabelas inteiras."""
        if not (self.filtros or self.cobrir):
            return {}
        nomes = {tabela: [coluna for coluna, _ in campos] for tabela, campos in self._todas_as_colunas.items()}
        return regras.fontes(self.filtros, nomes, self.ligacoes)

    @cached_property
    def ligacoes(self):
        """As chaves estrangeiras de uma coluna so: (tabela, coluna, destino, coluna do destino)."""
        return self.buscar(
            """SELECT origem.relname, a.attname, destino.relname, b.attname
               FROM pg_constraint c
               JOIN pg_class origem ON origem.oid = c.conrelid
               JOIN pg_class destino ON destino.oid = c.confrelid
               JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
               JOIN pg_attribute b ON b.attrelid = c.confrelid AND b.attnum = c.confkey[1]
               WHERE c.contype = 'f' AND cardinality(c.conkey) = 1
                 AND origem.relnamespace = 'public'::regnamespace
                 AND destino.relnamespace = 'public'::regnamespace""")

    @cached_property
    def colunas(self):
        """{tabela: [(coluna, tipo)]} do que a pessoa pode ler."""
        if self.bloqueio:
            return {}
        inteiras = not (self.filtros or self.cobrir)
        return {tabela: campos for tabela, campos in self._todas_as_colunas.items()
                if inteiras or tabela in self.fontes}

    def preparar(self, sql):
        """O SQL que vai rodar: conferido e, se for o caso, so com o pedaco permitido."""
        arvore = validador.validar(sql, self.colunas, self.existentes)
        return validador.escrever(validador.cobrir(arvore, self.fontes))


_acesso = ContextVar("acesso", default=None)


def acesso_atual():
    acesso = _acesso.get()
    if not acesso:  # esquecer de dizer quem le nunca pode abrir o banco de alguem
        raise ErroBanco("Não sei de qual empresa são os dados. Entre de novo.")
    return acesso


@contextmanager
def usar(acesso):
    """Dentro deste bloco (e so nesta linha de execucao), os dados sao os deste acesso."""
    anterior = _acesso.set(acesso)
    try:
        yield acesso
    finally:
        _acesso.reset(anterior)


def limites():
    """O que o modelo precisa saber sobre o alcance da pessoa ("" = ela ve tudo)."""
    acesso = acesso_atual()
    if acesso.bloqueio:
        return f"Esta pessoa não vê nenhum dado da empresa agora. Se ela pedir dados, explique: {acesso.bloqueio}"
    if acesso.restricoes:
        return (f"Esta pessoa vê só uma parte dos dados ({'; '.join(acesso.restricoes)}), e o programa já "
                "aplica isso sozinho: não repita esse filtro no SQL. Os totais são só dessa parte, "
                "nunca da empresa inteira: deixe isso claro na resposta.")
    return ""


def _buscar(sql, parametros=None):
    return acesso_atual().buscar(sql, parametros)


def listar_tabelas():
    """Nomes das tabelas que a pessoa pode ler."""
    return sorted(acesso_atual().colunas)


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


def descrever_tabelas(nomes):
    """Descreve as tabelas pedidas, com os indices, e, se couber, as vizinhas."""
    catalogo = [DESCRICAO_DO_CATALOGO] if CATALOGO in nomes else []
    nomes = [nome for nome in nomes if nome != CATALOGO]
    if not nomes:
        return "\n".join(catalogo)
    referenciadas = {destino for _, _, destino in _ligacoes(nomes)}
    vizinhas = sorted(referenciadas.union(_pontes(nomes)) - set(nomes))
    todas = [*nomes, *vizinhas]
    colunas = acesso_atual().colunas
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
    acesso = acesso_atual()
    sql = acesso.preparar(sql)
    try:
        return _executar(sql)
    except psycopg.errors.InsufficientPrivilege:
        # "*" pede tambem as colunas bloqueadas, e o PostgreSQL recusa a consulta toda
        colunas = {tabela: campos for tabela, campos in acesso.colunas.items()
                   if re.search(rf"\b{tabela}\b", sql, re.IGNORECASE)}
    try:
        return _executar(_escrever_colunas(sql, colunas))
    except psycopg.errors.InsufficientPrivilege:  # "*" sem o nome da tabela
        return _executar(_cobrir_tabelas(sql, colunas))


def _executar(sql):
    # o limite vai na propria consulta: o PostgreSQL para cedo e so manda essas linhas
    limitada = f"SELECT * FROM (\n{sql}\n) AS consulta LIMIT {MAXIMO_DE_LINHAS + 1}"
    with acesso_atual().conectar() as conexao:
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
