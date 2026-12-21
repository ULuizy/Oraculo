"""Onde fica o que o Oraculo aprende: o banco "oraculo", separado dos dados da empresa.

Cada lembranca tem dono e data. Esquecer so marca a data: nada e apagado, e quem
garante isso e o proprio PostgreSQL (o usuario do app nao tem DELETE).
"""

import getpass
from collections import namedtuple
from contextlib import contextmanager
from contextvars import ContextVar

import psycopg

from app import banco

NOME_BANCO = "oraculo"
USUARIO = "oraculo_app"
SENHA = "PG_SENHA_APP"  # nome da variavel no .env

Lembranca = namedtuple("Lembranca", "id tipo texto criada_em esquecida_em")


_usuario_da_web = ContextVar("usuario_da_web", default=None)


def dono():
    """De quem e a memoria: de quem entrou pela web ou, no terminal, do Windows."""
    return _usuario_da_web.get() or getpass.getuser()


@contextmanager
def como(usuario):
    """Dentro deste bloco (e so nesta linha de execucao), a memoria e a do "usuario"."""
    anterior = _usuario_da_web.set(usuario)
    try:
        yield
    finally:
        _usuario_da_web.reset(anterior)


@contextmanager
def conexao():
    """Uma transacao: grava tudo ao sair, ou nada se der erro."""
    try:
        with banco.conectar(NOME_BANCO, USUARIO, SENHA) as aberta:
            yield aberta
    except (banco.ErroBanco, psycopg.Error) as erro:
        raise banco.ErroBanco(
            "Não consegui acessar a memória. Ligue o PostgreSQL com o iniciar.bat; "
            "se ela ainda não foi criada, rode o instalar.bat."
        ) from erro


def listar(historico=False):
    """As lembrancas do dono, da mais antiga para a mais nova.

    Com "historico", vem tambem as esquecidas.
    """
    with conexao() as aberta:
        linhas = aberta.execute(
            "SELECT id, tipo, texto, criada_em, esquecida_em FROM lembrancas "
            "WHERE usuario = %s AND (esquecida_em IS NULL OR %s) ORDER BY id",
            (dono(), historico),
        ).fetchall()
    return [Lembranca(*linha) for linha in linhas]


def mudar(esquecer=(), novas=()):
    """Marca como esquecidas (por id) e grava as novas, cada uma (tipo, texto)."""
    with conexao() as aberta:
        aberta.execute(
            "UPDATE lembrancas SET esquecida_em = now() "
            "WHERE usuario = %s AND id = ANY(%s) AND esquecida_em IS NULL",
            (dono(), list(esquecer)),
        )
        aberta.cursor().executemany(
            "INSERT INTO lembrancas (usuario, tipo, texto) VALUES (%s, %s, %s)",
            [(dono(), tipo, texto) for tipo, texto in novas],
        )
