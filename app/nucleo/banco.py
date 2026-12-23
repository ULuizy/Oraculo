"""Os dados da empresa: o que uma pessoa pode ler, e por onde.

Cada pessoa le pelo seu Acesso: o banco que a empresa dela conectou (conexoes.py), nos schemas que
ela escolheu e com os filtros que valem para a pessoa. Uma consulta passa por tres travas: o
validador (so SELECT, e so as tabelas liberadas), a sessao de leitura e o usuario do banco, que nao
pode escrever (conferido ao conectar). Como falar com cada tipo de banco fica em conectores/.
"""

import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property
from typing import Callable, NamedTuple

from sqlglot import exp

from app.nucleo import filtros as regras
from app.nucleo import validador
from app.nucleo.conectores import Destino, ErroBanco, ErroDeConexao, ErroDeConsulta
from app.nucleo.conectores.base import Conector

MAXIMO_DE_LINHAS = 50
LIMITE_DESCRICAO = 12_000  # caracteres; acima disso, tabelas vizinhas ficam de fora
VALIDADE_DA_ESTRUTURA = 600  # segundos; ler de novo a cada pergunta custaria varias idas ao banco

ERRO_DE_CONSULTA = ErroDeConsulta  # o chat nao precisa conhecer os conectores

# "tabela" a mais na lista, para perguntas sobre o proprio banco
CATALOGO = "estrutura_do_banco"
COLUNAS_DO_CATALOGO = {
    "tables": ("table_schema", "table_name"),
    "columns": ("table_schema", "table_name", "column_name", "data_type"),
}
DESCRICAO_DO_CATALOGO = "\n".join(
    f"information_schema.{nome}({', '.join(colunas)})" for nome, colunas in COLUNAS_DO_CATALOGO.items())

# Colunas que o chat NUNCA le, em qualquer tabela. Na duvida, bloqueamos.
COLUNAS_BLOQUEADAS = re.compile(
    r"passw|senha|token|secret|segredo|api_?key|(^|_)key(_|$)"
    r"|chave_(api|secreta|privada|acesso|pix)|credential|credencia|private|privad"
    r"|refresh|webhook|(^|_)hash|pwd|cookie|(^|_)otp|authorization|certificad"
    r"|json|invoice_url|^cpf$|^rg$",
    re.IGNORECASE,
)
TIPOS_BLOQUEADOS = {"json", "jsonb"}  # campo livre: pode guardar qualquer coisa

TIPOS_CURTOS = {
    "character varying": "varchar",
    "timestamp with time zone": "timestamptz",
    "timestamp without time zone": "timestamp",
    "double precision": "float",
}


def coluna_bloqueada(coluna, tipo):
    return tipo in TIPOS_BLOQUEADOS or bool(COLUNAS_BLOQUEADAS.search(coluna))


class Estrutura(NamedTuple):
    """O que existe nos schemas escolhidos, ja sem as colunas que o chat nunca le."""

    tabelas: dict  # {"schema.tabela": filtros.Tabela}
    ligacoes: list  # [(tabela, coluna, destino, coluna do destino)]
    indices: dict  # {tabela: [colunas de cada indice]}


def ler_estrutura(conector, conexao, schemas):
    tabelas = {}
    for schema, nome, coluna, tipo, legivel in conector.colunas(conexao, schemas):
        if "." in schema or "." in nome:  # "a.b.c" poderia ser duas tabelas: fica de fora
            continue
        tabela = tabelas.setdefault(f"{schema}.{nome}", {"schema": schema, "nome": nome, "colunas": {}, "inteira": True})
        if legivel and not coluna_bloqueada(coluna, tipo):
            tabela["colunas"][coluna] = TIPOS_CURTOS.get(tipo, tipo)
        else:
            tabela["inteira"] = False
    tabelas = {chave: regras.Tabela(**campos) for chave, campos in tabelas.items() if campos["colunas"]}
    ligacoes = [(f"{a}.{b}", coluna, f"{c}.{d}", destino)
                for a, b, coluna, c, d, destino in conector.ligacoes(conexao, schemas)]
    por_indice = {}
    for schema, nome, indice, coluna in conector.indices(conexao, schemas):
        por_indice.setdefault((f"{schema}.{nome}", indice), []).append(coluna)
    indices = {}
    for (chave, _), colunas in por_indice.items():
        indices.setdefault(chave, []).append(tuple(colunas))
    return Estrutura(tabelas, ligacoes, indices)


_estruturas = {}  # numero da conexao -> (quando foi lida, Estrutura)


@dataclass
class Acesso:
    """O que uma pessoa pode ler, e por onde. Vale por uma pergunta."""

    conector: Conector | None = None  # None: a empresa nao tem banco conectado
    destino: Callable[[], Destino] | None = None  # so abre a senha guardada na hora de conectar
    schemas: tuple = ()
    numero: int | None = None  # o da conexao, que muda quando a empresa conecta outra vez
    filtros: tuple = ()
    restricoes: tuple = ()  # os filtros da pessoa, em texto, para avisar que ela ve so uma parte
    bloqueio: str = ""  # por que a pessoa nao ve dado nenhum, em texto para ela (vazio: ve)

    @property
    def conectado(self):
        return self.conector is not None

    @contextmanager
    def sessao(self):
        if not self.conectado:
            raise ErroDeConexao(self.bloqueio)
        with self.conector.sessao(self.destino()) as conexao:
            yield conexao

    @property
    def estrutura(self):
        """Tudo o que ha nos schemas da empresa, sem os filtros da pessoa."""
        lida_em, estrutura = _estruturas.get(self.numero, (0, None))
        if not estrutura or time.monotonic() - lida_em > VALIDADE_DA_ESTRUTURA:
            with self.sessao() as conexao:
                estrutura = ler_estrutura(self.conector, conexao, self.schemas)
            _estruturas[self.numero] = (time.monotonic(), estrutura)
        return estrutura

    @cached_property
    def fontes(self):
        """{tabela: o que ler no lugar dela}, so das que a pessoa pode ler."""
        if self.bloqueio:
            return {}
        estrutura = self.estrutura
        return regras.fontes(self.filtros, estrutura.tabelas, estrutura.ligacoes, self.conector.cercar)

    @cached_property
    def tabelas(self):
        """{"schema.tabela": Tabela} do que a pessoa pode ler."""
        return {chave: self.estrutura.tabelas[chave] for chave in self.fontes}

    def _catalogo(self):
        """O information_schema, so com as tabelas que a pessoa le."""
        por_schema = {}
        for tabela in self.tabelas.values():
            por_schema.setdefault(tabela.schema, []).append(tabela.nome)
        visiveis = exp.or_(*(
            exp.and_(exp.column("table_schema").eq(exp.Literal.string(schema)),
                     exp.column("table_name").isin(*map(exp.Literal.string, nomes)))
            for schema, nomes in por_schema.items())) if por_schema else exp.false()
        return {f"information_schema.{nome}": exp.select(*(exp.alias_(exp.column(c), c) for c in colunas))
                .from_(exp.table_(nome, db="information_schema")).where(visiveis.copy())
                for nome, colunas in COLUNAS_DO_CATALOGO.items()}

    def preparar(self, sql):
        """O SQL que vai rodar: conferido, e lendo so o pedaco permitido."""
        catalogo = self._catalogo() if "information_schema" in sql.lower() else {}
        return validador.preparar(sql, self.conector, {**self.fontes, **catalogo})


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
        return ("Esta pessoa não vê nenhum dado da empresa agora. Converse normalmente sobre qualquer outro "
                f"assunto; se ela pedir dados da empresa, explique: {acesso.bloqueio}")
    if acesso.restricoes:
        return (f"Esta pessoa vê só uma parte dos dados ({'; '.join(acesso.restricoes)}), e o programa já "
                "aplica isso sozinho: não repita esse filtro no SQL. Os totais são só dessa parte, "
                "nunca da empresa inteira: deixe isso claro na resposta.")
    return ""


def listar_tabelas():
    """As tabelas que a pessoa pode ler, como "schema.tabela"."""
    return sorted(acesso_atual().tabelas)


def _pontes(tabelas, ligacoes):
    """Outras tabelas que ligam duas ou mais das pedidas (ex.: muitos para muitos)."""
    destinos = {}
    for origem, _, destino, _ in ligacoes:
        if destino in tabelas:
            destinos.setdefault(origem, set()).add(destino)
    return {origem for origem, achados in destinos.items() if len(achados) > 1}


def descrever_tabelas(nomes):
    """Descreve as tabelas pedidas, com os indices, e, se couber, as vizinhas."""
    acesso = acesso_atual()
    textos = [DESCRICAO_DO_CATALOGO] if CATALOGO in nomes else []
    nomes = [nome for nome in nomes if nome != CATALOGO]
    if not nomes:
        return "\n".join(textos)
    _, ligacoes, indices = acesso.estrutura
    referenciadas = {destino for origem, _, destino, _ in ligacoes if origem in nomes}
    vizinhas = sorted(referenciadas.union(_pontes(nomes, ligacoes)) - set(nomes))
    apontam = {(origem, coluna): f" -> {destino}.{chave}" for origem, coluna, destino, chave in ligacoes}

    for chave in [*nomes, *vizinhas]:
        if chave not in acesso.tabelas:  # sem permissao de leitura
            continue
        colunas = acesso.tabelas[chave].colunas
        campos = ", ".join(f"{coluna} {tipo}{apontam.get((chave, coluna), '')}" for coluna, tipo in colunas.items())
        texto = f"{chave}({campos})"
        uteis = dict.fromkeys(  # sem repetidos, e so com colunas que o chat le
            f"({', '.join(indice)})" for indice in indices.get(chave, []) if set(indice) <= set(colunas))
        if uteis:
            texto += f" índices: {', '.join(uteis)}"
        if chave in vizinhas and len("\n".join(textos + [texto])) > LIMITE_DESCRICAO:
            continue
        textos.append(texto)
    return "\n".join(textos)


def consultar(sql):
    """Executa UMA consulta de leitura. "*" traz so as colunas liberadas.

    Devolve (colunas, linhas, cortado). "cortado" e True quando havia mais
    linhas do que o limite, para ninguem achar que viu o resultado inteiro.
    """
    acesso = acesso_atual()
    if not acesso.conectado:
        raise ErroDeConexao(acesso.bloqueio)
    pronto = acesso.preparar(sql)
    with acesso.sessao() as conexao:
        colunas, linhas = acesso.conector.consultar(conexao, pronto, MAXIMO_DE_LINHAS + 1)
    return colunas, linhas[:MAXIMO_DE_LINHAS], len(linhas) > MAXIMO_DE_LINHAS
