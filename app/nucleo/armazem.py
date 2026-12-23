"""Onde fica o que o Oraculo aprende: o banco "oraculo", separado dos dados da empresa.

Cada lembranca tem dono e data. Esquecer so marca a data: nada e apagado, e quem
garante isso e o proprio PostgreSQL (o usuario do app nao tem DELETE).
"""

import getpass
from collections import defaultdict, deque, namedtuple
from contextlib import contextmanager
from contextvars import ContextVar

import psycopg

from app import config
from app.nucleo.conectores import ErroBanco

NOME_BANCO = "oraculo"
USUARIO = "oraculo_app"
SENHA = "PG_SENHA_APP"  # nome da variavel no .env
CONEXOES_GUARDADAS = 4  # abertas a espera da proxima consulta; abrir uma nova custa uns 27 ms

Lembranca = namedtuple("Lembranca", "id tipo texto criada_em esquecida_em")


def conectar(nome_do_banco, usuario, senha):
    """Uma conexao com o PostgreSQL do proprio Oraculo. "senha" e o NOME da variavel no .env."""
    try:
        return psycopg.connect(host=config.ESTE_PC, port=config.PG_PORTA, dbname=nome_do_banco, user=usuario,
                               password=config.ler_env().get(senha, ""), connect_timeout=5)
    except psycopg.OperationalError as erro:
        raise ErroBanco(f"Não consegui abrir o banco {nome_do_banco}. Ligue o PostgreSQL com o iniciar.bat.") from erro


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
        except ErroBanco:  # quem precisar do banco vai avisar o que fazer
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


_guardadas = defaultdict(deque)  # nome do banco -> conexoes livres


def _pegar_conexao():
    """Uma conexao livre que ainda responda (o PostgreSQL pode ter reiniciado), ou uma nova."""
    livres = _guardadas[NOME_BANCO]
    while livres:
        aberta = livres.pop()
        try:
            aberta.execute("SELECT 1")
            return aberta
        except psycopg.Error:
            aberta.close()
    return conectar(NOME_BANCO, USUARIO, SENHA)


def fechar_conexoes():
    """Para poder remover o banco (os testes fazem isso)."""
    for livres in _guardadas.values():
        while livres:
            livres.pop().close()


@contextmanager
def conexao():
    """Uma transacao: grava tudo ao sair, ou nada se der erro."""
    try:
        aberta = _pegar_conexao()
        livres = _guardadas[NOME_BANCO]
        try:
            yield aberta
            aberta.commit()
        except BaseException:
            aberta.close()  # fechar desfaz o que nao foi gravado
            raise
        if len(livres) < CONEXOES_GUARDADAS:
            livres.append(aberta)
        else:
            aberta.close()
    except (ErroBanco, psycopg.Error) as erro:
        raise ErroBanco(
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
