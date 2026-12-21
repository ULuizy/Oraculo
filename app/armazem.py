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


def na_web():
    return _usuario_da_web.get() is not None


_contas_do_windows = {}  # so guarda o que o banco respondeu, nunca uma falha


def _conta_do_windows(usuario_windows):
    """A conta (e-mail) ligada ao usuario do Windows por "usuarios.bat vincular", se houver."""
    if usuario_windows not in _contas_do_windows:
        try:
            with conexao() as aberta:
                linha = aberta.execute(
                    "SELECT nome FROM usuarios WHERE lower(usuario_windows) = lower(%s)",
                    (usuario_windows,),
                ).fetchone()
        except banco.ErroBanco:  # quem precisar do banco vai avisar o que fazer
            return usuario_windows
        _contas_do_windows[usuario_windows] = linha[0] if linha else usuario_windows
    return _contas_do_windows[usuario_windows]


def esquecer_contas_do_windows():
    """Depois de mudar um e-mail: o terminal volta a procurar a conta no banco."""
    _contas_do_windows.clear()


def dono():
    """De quem e a memoria: de quem entrou pela web ou, no terminal, da conta do Windows."""
    return _usuario_da_web.get() or _conta_do_windows(getpass.getuser())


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


def conta():
    """(e-mail, nome de exibicao) de quem esta falando, ou None se nao tem conta."""
    with conexao() as aberta:
        return aberta.execute(
            "SELECT nome, apelido FROM usuarios WHERE nome = %s AND desativado_em IS NULL",
            (dono(),),
        ).fetchone()


def papeis():
    """Os papeis do dono. O app so le: quem concede e o scripts.usuarios."""
    with conexao() as aberta:
        linhas = aberta.execute(
            "SELECT papel FROM papeis WHERE lower(usuario) = lower(%s) AND revogado_em IS NULL",
            (dono(),),
        ).fetchall()
    return [papel for (papel,) in linhas]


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
