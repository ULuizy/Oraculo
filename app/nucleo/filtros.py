"""Os filtros: que pedaco de cada tabela uma pessoa pode ver.

Um filtro (ex.: vendedor = 12) tem uma regra por tabela, que diz em qual coluna ele se aplica:
    vendas.leads -> vendedor_id   a coluna daquela tabela (sempre "schema.tabela")
    * -> vendedor_id              em toda tabela que tenha essa coluna
    vendas.produtos -> LIVRE      a tabela nao e restringida por este filtro
Tabela sem regra segue as ligacoes: o item de um lead so aparece se o lead aparecer (e, com mais
de uma ligacao, so se todas aparecerem). Se nem assim houver resposta, ela fica bloqueada.
Com varios filtros, todos valem ao mesmo tempo; um filtro nunca amplia o que o outro restringe.

As condicoes sao montadas como arvore (sqlglot), e cada banco recebe no dialeto dele.
"""

import re
from typing import NamedTuple

from sqlglot import exp

TODAS = "*"
LIVRE = None  # no lugar da coluna
MAXIMO_DE_LIGACOES = 3  # de tabela em tabela, ate achar uma com regra
TIPO_DE_NUMERO = re.compile(r"^(tiny|small|medium|big)?int(eger)?\b|^(numeric|decimal|float|real|double|(small)?money)\b", re.I)
NUMERO = re.compile(r"-?\d+(\.\d+)?", re.ASCII)


class Tabela(NamedTuple):
    schema: str
    nome: str
    colunas: dict  # {coluna: tipo}, so as que o chat pode ler
    inteira: bool = False  # nao ha coluna escondida: pode ser lida direto

    @property
    def chave(self):
        return f"{self.schema}.{self.nome}"

    def como_fonte(self):
        return exp.table_(self.nome, db=self.schema, quoted=True)


class Filtro(NamedTuple):
    nome: str
    valores: tuple
    regras: dict  # {"schema.tabela" ou TODAS: coluna ou LIVRE}

    def em_texto(self):
        return f"{self.nome}: {', '.join(self.valores)}"


def _coluna(nome):
    return exp.column(nome, quoted=True)


def valor_serve(tipo, valor):
    """O MySQL le "12abc" como 12: numa coluna de numero, so aceitamos numero."""
    return bool(NUMERO.fullmatch(valor)) if TIPO_DE_NUMERO.search(tipo) else True


def condicao(coluna, tipo, valores):
    """Os valores vao como texto e o banco converte: o indice da coluna continua valendo."""
    if not valores or not all(valor_serve(tipo, valor) for valor in valores):
        return exp.false()
    return _coluna(coluna).isin(*map(exp.Literal.string, valores))


def selecionar(tabela, colunas, condicoes=()):
    """O SELECT de um pedaco da tabela."""
    return exp.select(*map(_coluna, colunas)).from_(tabela.como_fonte()).where(*condicoes)


def _diretas(filtro, tabelas):
    """{tabela: condicao} das tabelas com regra propria (LIVRE = sem condicao)."""
    diretas = {}
    for chave, tabela in tabelas.items():
        coluna = filtro.regras.get(chave, filtro.regras.get(TODAS, LIVRE))
        if chave in filtro.regras and coluna is LIVRE:
            diretas[chave] = LIVRE
        elif coluna in tabela.colunas:
            diretas[chave] = condicao(coluna, tabela.colunas[coluna], filtro.valores)
    return diretas


def condicoes_do_filtro(filtro, tabelas, ligacoes):
    """{tabela: condicao} de tudo o que o filtro sabe restringir; o que falta esta bloqueado."""
    prontas = _diretas(filtro, tabelas)
    # uma regra escrita para a tabela, mas com coluna que nao existe, bloqueia: nao adivinha outra
    fora = set(filtro.regras) - set(prontas)
    for _ in range(MAXIMO_DE_LIGACOES):
        caminhos = {}
        for chave, coluna, destino, da_ligacao in ligacoes:
            if (chave in tabelas and chave not in prontas and chave not in fora and prontas.get(destino) is not None
                    and coluna in tabelas[chave].colunas and da_ligacao in tabelas[destino].colunas):
                caminhos.setdefault(chave, []).append(_coluna(coluna).isin(
                    query=selecionar(tabelas[destino], [da_ligacao], [prontas[destino].copy()])))
        if not caminhos:
            break
        prontas.update({chave: exp.and_(*achados) for chave, achados in caminhos.items()})
    return prontas


def fontes(filtros, tabelas, ligacoes, cercar):
    """{tabela: o que ler no lugar dela}. Tabela que nao aparece aqui esta bloqueada.

    "cercar" e do conector: obriga o banco a aplicar as condicoes antes do resto da consulta.
    """
    por_filtro = [condicoes_do_filtro(filtro, tabelas, ligacoes) for filtro in filtros]
    prontas = {}
    for chave, tabela in tabelas.items():
        if not all(chave in condicoes for condicoes in por_filtro):
            continue
        condicoes = [c[chave].copy() for c in por_filtro if c[chave] is not LIVRE]
        if condicoes:
            prontas[chave] = cercar(selecionar(tabela, tabela.colunas, condicoes))
        else:
            prontas[chave] = tabela.como_fonte() if tabela.inteira else selecionar(tabela, tabela.colunas)
    return prontas
