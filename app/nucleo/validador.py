"""O validador de leitura: so deixa passar UMA consulta que le, e so o que e permitido.

Ele entende o SQL (biblioteca sqlglot) em vez de procurar palavras proibidas. O que nao
reconhece, recusa. O que roda no banco e o texto refeito a partir do que ele entendeu:
assim nada passa por ele de um jeito e chega ao banco de outro.

Toda tabela citada e trocada pela "fonte" dela, escrita por nos (veja filtros.py). A consulta do
modelo nunca escolhe o que e lido: so escolhe entre as fontes.
"""

import logging

import sqlglot
from sqlglot import exp

from app.nucleo.conectores import ErroDeConsulta

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # o que ele nao entende ja vira recusa
PROIBIDO = (exp.DML, exp.DDL, exp.Command, exp.Create, exp.Drop, exp.Alter, exp.Copy, exp.Into,
            exp.Lock, exp.Placeholder, exp.Parameter, exp.SessionParameter, exp.Operator, exp.TableSample,
            exp.NextValueFor, exp.ReadCSV, exp.ReadParquet, exp.DynamicIdentifier,
            exp.ByteString, exp.UnicodeString)  # E'...' e U&'...': escapes que cada um le de um jeito
DO_WITH = "oraculo_"  # na frente do nome de todo WITH, para ele nunca se passar por uma tabela


class ConsultaRecusada(ErroDeConsulta):
    """O motivo vai para o modelo, que tenta escrever de outro jeito."""


def preparar(sql, conector, fontes):
    """O texto que vai rodar. "fontes": {"schema.tabela": SELECT do pedaco que a pessoa le}."""
    arvore = _entender(sql, conector.dialeto)
    _conferir_partes(arvore, conector.funcoes)
    aceitas = _renomear_with(arvore, fontes)
    for tabela in list(arvore.find_all(exp.Table)):
        if id(tabela) in aceitas or _e_funcao(tabela):
            continue
        fonte = _fonte_de(tabela, fontes)
        apelido = tabela.args.get("alias") or exp.TableAlias(this=tabela.this.copy())
        aceitas.update(map(id, fonte.find_all(exp.Table)))
        if isinstance(fonte, exp.Table):
            fonte.set("alias", apelido.copy())
            tabela.replace(fonte)
        else:
            tabela.replace(exp.Subquery(this=fonte, alias=apelido.copy()))
    for coluna in arvore.find_all(exp.Column):  # schema.tabela.coluna: a tabela agora e um apelido
        coluna.set("db", None)
        coluna.set("catalog", None)
    # confere o proprio trabalho: nenhuma tabela pode ter ficado como o modelo escreveu
    if any(id(tabela) not in aceitas and not _e_funcao(tabela) for tabela in arvore.find_all(exp.Table)):
        raise ConsultaRecusada("Não consegui aplicar as permissões nessa consulta. Escreva mais simples.")
    return arvore.sql(dialect=conector.dialeto, comments=False)


def _entender(sql, dialeto):
    try:
        comandos = [comando for comando in sqlglot.parse(sql, read=dialeto)
                    if comando and not isinstance(comando, exp.Semicolon)]  # so um comentario depois do ";"
    except sqlglot.errors.SqlglotError as erro:
        raise ConsultaRecusada("Não entendi esse SQL. Escreva um SELECT simples.") from erro
    if len(comandos) != 1:
        raise ConsultaRecusada("Escreva um comando só.")
    if not isinstance(comandos[0], exp.Query):
        raise ConsultaRecusada("Só é permitido consultar (SELECT).")
    return comandos[0]


def _conferir_partes(arvore, funcoes):
    for no in arvore.walk():
        if isinstance(no, PROIBIDO):
            raise ConsultaRecusada("Só é permitido consultar (SELECT) simples, sem alterar nem travar nada.")
        # funcao que a biblioteca nao conhece: ha as que leem arquivos, rodam outro SQL ou mudam a sessao
        if isinstance(no, exp.Anonymous) and no.name.lower() not in funcoes:
            raise ConsultaRecusada(f"A função {no.name.lower()} não é permitida.")
        if isinstance(no, exp.Dot) and isinstance(no.expression, exp.Func):
            raise ConsultaRecusada("Chame a função sem o nome do schema.")


def _e_funcao(tabela):
    """generate_series e parecidas no FROM: o nome da funcao ja foi conferido."""
    return isinstance(tabela.this, exp.Func) and not tabela.args.get("db")


def _renomear_with(arvore, fontes):
    """Da um nome so nosso a cada WITH e a quem o cita. Devolve essas citacoes (os id)."""
    reais = {chave.partition(".")[2].casefold() for chave in fontes}
    nomes = set()
    for cte in arvore.find_all(exp.CTE):
        nome = cte.args["alias"].this
        if not isinstance(cte.this, exp.Query):
            raise ConsultaRecusada("Só é permitido consultar (SELECT), também dentro do WITH.")
        if nome.name.casefold() in reais:
            raise ConsultaRecusada(f'Dê outro nome ao WITH "{nome.name}": já existe uma tabela assim.')
        nomes.add(nome.name.casefold())
        nome.set("this", DO_WITH + nome.name)
    citacoes = set()
    for tabela in arvore.find_all(exp.Table):
        nome = tabela.this
        if (isinstance(nome, exp.Identifier) and not tabela.args.get("db") and not tabela.args.get("catalog")
                and nome.name.casefold() in nomes):
            _exigir_simples(tabela)
            if not tabela.args.get("alias"):
                tabela.set("alias", exp.TableAlias(this=nome.copy()))
            nome.set("this", DO_WITH + nome.name)
            citacoes.add(id(tabela))
    return citacoes


def _exigir_simples(tabela):
    if any(valor for chave, valor in tabela.args.items() if chave not in ("this", "db", "alias")):
        raise ConsultaRecusada("Escreva a tabela de um jeito mais simples no FROM, só do banco da empresa.")


def _fonte_de(tabela, fontes):
    """Uma copia da fonte da tabela citada. O nome so serve para achar: o que roda e a fonte."""
    if not isinstance(tabela.this, exp.Identifier):
        raise ConsultaRecusada("Use só tabelas do banco da empresa.")
    _exigir_simples(tabela)
    nome = f"{tabela.db}.{tabela.name}" if tabela.db else tabela.name
    if nome in fontes:
        return fontes[nome].copy()
    if tabela.db:
        achadas = [chave for chave in fontes if chave.casefold() == nome.casefold()]
    else:
        achadas = [chave for chave in fontes if chave.partition(".")[2].casefold() == nome.casefold()]
    if len(achadas) > 1:
        raise ConsultaRecusada(f"Há mais de uma tabela {nome}. Escreva qual: {', '.join(achadas)}.")
    if not achadas:
        raise ConsultaRecusada(f"A tabela {nome} não existe ou não está liberada para esta pessoa.")
    return fontes[achadas[0]].copy()
