"""As empresas: cada uma com o seu banco, os seus textos e as suas pessoas.

Quem fala pertence a uma empresa so, e e daqui que sai o acesso dela aos dados
(banco.Acesso). A conexao e o filtro fixo de uma empresa so se cadastram no PC (empresas.bat).
"""

from typing import NamedTuple

from app.nucleo import armazem, banco
from app.nucleo.filtros import Filtro

DA_CASA = 1  # a primeira empresa: o banco e os textos que ja existiam antes de haver empresas
FILTRO_DA_EMPRESA = "empresa"
NAO_LIBERADO = "A sua empresa ainda não liberou os dados para você. Fale com ela."
SEM_BANCO = ("A sua empresa ainda não tem um banco de dados conectado. Quem conecta é o administrador "
             "do Oráculo.")
SEM_EMPRESA = "Esta conta não está ligada a nenhuma empresa ativa."


class Empresa(NamedTuple):
    id: int
    nome: str
    host: str | None  # sem banco conectado, os cinco sao None
    porta: int | None
    banco: str | None
    usuario_do_banco: str | None
    senha_env: str | None  # o NOME da senha no .env; a senha nunca fica no banco
    filtro_valores: list | None  # quando varias empresas moram no mesmo banco
    ve_tudo: bool  # a pessoa que fala ve todos os dados da empresa?


_EMPRESA = "e.id, e.nome, e.host, e.porta, e.banco, e.usuario_do_banco, e.senha_env, e.filtro_valores"


def atual():
    """A empresa de quem esta falando. Sem empresa, ninguem ve nada: levanta ErroBanco."""
    with armazem.conexao() as conexao:
        linha = conexao.execute(
            f"SELECT {_EMPRESA}, u.ve_tudo FROM usuarios u JOIN empresas e ON e.id = u.empresa_id "
            "WHERE u.nome = %s AND u.desativado_em IS NULL AND e.desativada_em IS NULL",
            (armazem.dono(),),
        ).fetchone()
        if not linha and not armazem.na_web():  # o terminal do PC sem conta vinculada, como sempre foi
            linha = conexao.execute(
                f"SELECT {_EMPRESA}, true FROM empresas e WHERE e.id = %s AND e.desativada_em IS NULL",
                (DA_CASA,)).fetchone()
    if not linha:
        raise banco.ErroBanco(SEM_EMPRESA)
    return Empresa(*linha)


def regras_da_empresa(conexao, empresa_id):
    """{tabela: coluna} do filtro fixo da empresa (empresas.bat regra)."""
    return dict(conexao.execute(
        "SELECT tabela, coluna FROM regras_de_filtro WHERE empresa_id = %s AND da_empresa "
        "AND nome = %s AND removida_em IS NULL", (empresa_id, FILTRO_DA_EMPRESA)).fetchall())


def filtros_de(conexao, usuario):
    """Os filtros que valem hoje para a pessoa: cada um e so dela."""
    return [Filtro(nome, tuple(valores), regras) for nome, valores, regras in conexao.execute(
        "SELECT nome, valores, regras FROM filtros_da_pessoa WHERE usuario = %s AND removido_em IS NULL "
        "ORDER BY nome", (usuario,))]


def _acesso(conexao, empresa, pessoais=(), bloqueio=""):
    if not empresa.banco:
        return banco.Acesso("", bloqueio=SEM_BANCO)
    da_empresa = []
    if empresa.filtro_valores is not None:
        da_empresa = [Filtro(FILTRO_DA_EMPRESA, tuple(empresa.filtro_valores),
                             regras_da_empresa(conexao, empresa.id))]
    return banco.Acesso(
        empresa.banco, empresa.usuario_do_banco, empresa.senha_env, empresa.host, empresa.porta,
        filtros=(*da_empresa, *pessoais),
        restricoes=tuple(filtro.em_texto() for filtro in pessoais),
        bloqueio=bloqueio,
        # no banco da casa, as colunas de senha ja sao bloqueadas pelo proprio PostgreSQL
        cobrir=empresa.id != DA_CASA,
    )


def acesso(so_da_empresa=False):
    """O que quem fala pode ler agora. "so_da_empresa" ignora os filtros da pessoa (telas do gestor)."""
    empresa = atual()
    with armazem.conexao() as conexao:
        if so_da_empresa or empresa.ve_tudo:
            return _acesso(conexao, empresa)
        pessoais = filtros_de(conexao, armazem.dono())
        return _acesso(conexao, empresa, pessoais, bloqueio="" if pessoais else NAO_LIBERADO)


def acesso_da_empresa(numero):
    """O alcance da empresa inteira, para conferir no PC (empresas.bat testar)."""
    with armazem.conexao() as conexao:
        linha = conexao.execute(f"SELECT {_EMPRESA}, true FROM empresas e WHERE e.id = %s", (numero,)).fetchone()
        return _acesso(conexao, Empresa(*linha))


def e_subconta(alvo):
    """A conta "alvo" e da empresa de quem fala, e nao e a do administrador do Oraculo?"""
    with armazem.conexao() as conexao:
        return conexao.execute(
            "SELECT 1 FROM usuarios u WHERE u.nome = %s AND u.empresa_id = %s AND NOT EXISTS ("
            "  SELECT 1 FROM papeis p WHERE lower(p.usuario) = u.nome AND p.papel = 'administrador' "
            "  AND p.revogado_em IS NULL)", (alvo, atual().id)).fetchone() is not None
