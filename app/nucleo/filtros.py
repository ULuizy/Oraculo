"""Os filtros: que pedaco de cada tabela uma pessoa pode ver.

Um filtro (ex.: vendedor = 12) tem uma regra por tabela, que diz em qual coluna ele se aplica:
    leads.vendedor_id        a coluna daquela tabela
    *.vendedor_id            em toda tabela que tenha essa coluna
    produtos -> LIVRE        a tabela nao e restringida por este filtro
Tabela sem regra segue as ligacoes: o item de um lead so aparece se o lead aparecer (e, com mais
de uma ligacao, so se todas aparecerem). Se nem assim houver resposta, ela fica bloqueada.
Com varios filtros, todos valem ao mesmo tempo; um filtro nunca amplia o que o outro restringe.
"""

from typing import NamedTuple

TODAS = "*"
LIVRE = None  # no lugar da coluna
MAXIMO_DE_LIGACOES = 3  # de tabela em tabela, ate achar uma com regra


class Filtro(NamedTuple):
    nome: str
    valores: tuple
    regras: dict  # {tabela ou TODAS: coluna ou LIVRE}

    def em_texto(self):
        return f"{self.nome}: {', '.join(self.valores)}"


def _nome(texto):
    return '"' + texto.replace('"', '""') + '"'


def _texto(valor):
    return "'" + valor.replace("'", "''") + "'"


def condicao(coluna, valores):
    """Os valores vao como texto e o PostgreSQL converte: o indice da coluna continua valendo."""
    if not valores:
        return "FALSE"
    return f"{_nome(coluna)} IN ({', '.join(map(_texto, valores))})"


def selecionar(tabela, colunas, condicoes=()):
    """O SELECT de um pedaco da tabela."""
    texto = f"SELECT {', '.join(map(_nome, colunas))} FROM public.{_nome(tabela)}"
    if condicoes:
        # OFFSET 0 faz o PostgreSQL filtrar antes de tudo: sem ele, uma mensagem de erro da
        # consulta poderia mostrar um valor de uma linha que a pessoa nao pode ver
        texto += f" WHERE {' AND '.join(f'({condicao})' for condicao in condicoes)} OFFSET 0"
    return texto


def _diretas(filtro, colunas):
    """{tabela: condicao} das tabelas com regra propria ("" = livre)."""
    diretas = {}
    for tabela, nomes in colunas.items():
        coluna = filtro.regras.get(tabela, filtro.regras.get(TODAS, LIVRE))
        if tabela in filtro.regras and coluna is LIVRE:
            diretas[tabela] = ""
        elif coluna in nomes:
            diretas[tabela] = condicao(coluna, filtro.valores)
    return diretas


def condicoes_do_filtro(filtro, colunas, ligacoes):
    """{tabela: condicao} de tudo o que o filtro sabe restringir; o que falta esta bloqueado."""
    prontas = _diretas(filtro, colunas)
    # uma regra escrita para a tabela, mas com coluna que nao existe, bloqueia: nao adivinha outra
    fora = set(filtro.regras) - set(prontas)
    for _ in range(MAXIMO_DE_LIGACOES):
        caminhos = {}
        for tabela, coluna, destino, chave in ligacoes:
            if (tabela in colunas and tabela not in prontas and tabela not in fora
                    and prontas.get(destino) and coluna in colunas[tabela] and chave in colunas[destino]):
                caminhos.setdefault(tabela, []).append(
                    f"{_nome(coluna)} IN (SELECT {_nome(chave)} FROM public.{_nome(destino)} "
                    f"WHERE {prontas[destino]})")
        if not caminhos:
            break
        prontas.update({tabela: " AND ".join(achados) for tabela, achados in caminhos.items()})
    return prontas


def fontes(filtros, colunas, ligacoes):
    """{tabela: SELECT com o pedaco permitido}. Tabela que nao aparece aqui esta bloqueada."""
    por_filtro = [condicoes_do_filtro(filtro, colunas, ligacoes) for filtro in filtros]
    prontas = {}
    for tabela, nomes in colunas.items():
        if not all(tabela in condicoes for condicoes in por_filtro):
            continue
        prontas[tabela] = selecionar(
            tabela, nomes, [condicoes[tabela] for condicoes in por_filtro if condicoes[tabela]])
    return prontas
