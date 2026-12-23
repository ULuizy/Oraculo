"""As empresas: cada uma com o seu banco, os seus textos e as suas pessoas.

Quem fala pertence a uma empresa so, e e daqui que sai o acesso dela aos dados (banco.Acesso).
Quem conecta o banco e a propria empresa, na tela (conexoes.py).
"""

from datetime import datetime
from typing import NamedTuple

from app.nucleo import armazem, banco, cofre
from app.nucleo.conectores import TIPOS, Destino
from app.nucleo.filtros import Filtro

DA_CASA = 1  # a primeira empresa: a dos textos que ja existiam, e a do terminal sem conta vinculada
NAO_LIBERADO = "A sua empresa ainda não liberou os dados para você. Fale com ela."
SEM_BANCO = ("A sua empresa ainda não conectou um banco de dados. Quem conecta é a conta Empresa, na página "
             "Empresa, em Banco de dados.")
SEM_EMPRESA = "Esta conta não está ligada a nenhuma empresa ativa."


class Empresa(NamedTuple):
    id: int
    nome: str
    ve_tudo: bool  # a pessoa que fala ve todos os dados da empresa?


class Conexao(NamedTuple):
    numero: int
    empresa: int
    tipo: str
    host: str
    porta: int
    banco: str
    usuario: str
    senha_cifrada: str
    certificado: str
    schemas: list
    conectada_em: datetime

    def destino(self):
        """Com a senha aberta: so na hora de conectar."""
        senha = cofre.abrir(self.senha_cifrada, dono_no_cofre(self.empresa))
        return Destino(self.host, self.porta, self.banco, self.usuario, senha, self.certificado)


def dono_no_cofre(empresa):
    return f"banco da empresa {empresa}"


def atual():
    """A empresa de quem esta falando. Sem empresa, ninguem ve nada: levanta ErroBanco."""
    with armazem.conexao() as conexao:
        linha = conexao.execute(
            "SELECT e.id, e.nome, u.ve_tudo FROM usuarios u JOIN empresas e ON e.id = u.empresa_id "
            "WHERE u.nome = %s AND u.desativado_em IS NULL AND e.desativada_em IS NULL",
            (armazem.dono(),),
        ).fetchone()
        if not linha and not armazem.na_web():  # o terminal do PC sem conta vinculada, como sempre foi
            linha = conexao.execute(
                "SELECT id, nome, true FROM empresas WHERE id = %s AND desativada_em IS NULL",
                (DA_CASA,)).fetchone()
    if not linha:
        raise banco.ErroBanco(SEM_EMPRESA)
    return Empresa(*linha)


def conexao_de(empresa):
    """A conexao ativa da empresa, ou None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute(
            "SELECT id, empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, certificado, schemas, conectada_em "
            "FROM conexoes WHERE empresa_id = %s AND desconectada_em IS NULL", (empresa,)).fetchone()
    return linha and Conexao(*linha)


def filtros_de(conexao, usuario):
    """Os filtros que valem hoje para a pessoa: cada um e so dela."""
    return [Filtro(nome, tuple(valores), regras) for nome, valores, regras in conexao.execute(
        "SELECT nome, valores, regras FROM filtros_da_pessoa WHERE usuario = %s AND removido_em IS NULL "
        "ORDER BY nome", (usuario,))]


def acesso(so_da_empresa=False):
    """O que quem fala pode ler agora. "so_da_empresa" ignora os filtros da pessoa (telas do gestor)."""
    empresa = atual()
    conexao = conexao_de(empresa.id)
    if not conexao:
        return banco.Acesso(bloqueio=SEM_BANCO)
    pessoais, bloqueio = (), ""
    if not (so_da_empresa or empresa.ve_tudo):
        with armazem.conexao() as aberta:
            pessoais = tuple(filtros_de(aberta, armazem.dono()))
        bloqueio = "" if pessoais else NAO_LIBERADO
    return banco.Acesso(
        TIPOS[conexao.tipo], conexao.destino, tuple(conexao.schemas), conexao.numero, pessoais,
        restricoes=tuple(filtro.em_texto() for filtro in pessoais), bloqueio=bloqueio)


def e_subconta(alvo):
    """A conta "alvo" e da empresa de quem fala, e nao e a do administrador do Oraculo?"""
    with armazem.conexao() as conexao:
        return conexao.execute(
            "SELECT 1 FROM usuarios u WHERE u.nome = %s AND u.empresa_id = %s AND NOT EXISTS ("
            "  SELECT 1 FROM papeis p WHERE lower(p.usuario) = u.nome AND p.papel = 'administrador' "
            "  AND p.revogado_em IS NULL)", (alvo, atual().id)).fetchone() is not None
