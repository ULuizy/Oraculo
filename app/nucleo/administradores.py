"""Quem administra o Oraculo inteiro: um login so da pagina /admin.

Fica numa tabela propria, separada das contas do chat: um e-mail nunca esta nas duas (o banco confere),
entao o login de administrador nao entra no chat, e o do chat nao entra na administracao.
Administrador so nasce no PC, com o codigo (usuarios.bat superusuario).
"""

from functools import cache

from app.nucleo import armazem, usuarios


@cache
def _hash_de_ninguem():
    return usuarios.hash_da_senha("ninguem")


def hash_guardado(email):
    """O hash da senha de um administrador ativo, ou None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute("SELECT senha_hash FROM administradores WHERE email = %s AND desativado_em IS NULL",
                                (email,)).fetchone()
    return linha[0] if linha else None


def conferir(email, senha):
    """O hash, se e-mail e senha conferem; senao, None.

    Demora o mesmo quando o e-mail nao existe: o tempo nao pode contar quem e administrador.
    """
    guardado = hash_guardado(email)
    confere = usuarios.senha_confere(senha, guardado or _hash_de_ninguem())
    return guardado if guardado and confere else None


def trocar_senha(email, atual, nova):
    """O proprio administrador troca a senha. Devolve o hash novo."""
    if not conferir(email, atual):
        raise usuarios.SenhaAtualErrada("A senha atual não confere.")
    usuarios.validar_senha(email, nova)
    if nova == atual:
        raise usuarios.ContaRecusada("A senha nova precisa ser diferente da atual.")
    senha_hash = usuarios.hash_da_senha(nova)
    with armazem.conexao() as conexao:
        conexao.execute("UPDATE administradores SET senha_hash = %s WHERE email = %s AND desativado_em IS NULL",
                        (senha_hash, email))
    return senha_hash
