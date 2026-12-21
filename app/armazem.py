"""Onde fica o que o Oraculo aprende: o banco "oraculo", separado dos dados da empresa.

Cada lembranca tem dono e data. Esquecer so marca a data: nada e apagado, e quem
garante isso e o proprio PostgreSQL (o usuario do app nao tem DELETE).
"""

import getpass
from collections import namedtuple
from contextlib import contextmanager

import psycopg

from app import banco

NOME_BANCO = "oraculo"
USUARIO = "oraculo_app"
SENHA = "PG_SENHA_APP"  # nome da variavel no .env

Lembranca = namedtuple("Lembranca", "id tipo texto criada_em esquecida_em")


def dono():
    """De quem e a memoria. Enquanto nao ha login, e o usuario do Windows."""
    return getpass.getuser()


@contextmanager
def _conexao():
    """Uma transacao: grava tudo ao sair, ou nada se der erro."""
    try:
        with banco.conectar(NOME_BANCO, USUARIO, SENHA) as conexao:
            yield conexao
    except (banco.ErroBanco, psycopg.Error) as erro:
        raise banco.ErroBanco(
            "Não consegui acessar a memória. Ligue o PostgreSQL com o iniciar.bat; "
            "se ela ainda não foi criada, rode o instalar.bat."
        ) from erro


def listar(historico=False):
    """As lembrancas do dono, da mais antiga para a mais nova.

    Com "historico", vem tambem as esquecidas.
    """
    with _conexao() as conexao:
        linhas = conexao.execute(
            "SELECT id, tipo, texto, criada_em, esquecida_em FROM lembrancas "
            "WHERE usuario = %s AND (esquecida_em IS NULL OR %s) ORDER BY id",
            (dono(), historico),
        ).fetchall()
    return [Lembranca(*linha) for linha in linhas]


def mudar(esquecer=(), novas=()):
    """Marca como esquecidas (por id) e grava as novas, cada uma (tipo, texto)."""
    with _conexao() as conexao:
        conexao.execute(
            "UPDATE lembrancas SET esquecida_em = now() "
            "WHERE usuario = %s AND id = ANY(%s) AND esquecida_em IS NULL",
            (dono(), list(esquecer)),
        )
        conexao.cursor().executemany(
            "INSERT INTO lembrancas (usuario, tipo, texto) VALUES (%s, %s, %s)",
            [(dono(), tipo, texto) for tipo, texto in novas],
        )
