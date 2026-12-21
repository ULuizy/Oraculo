"""Quem pode entrar pela web: conferir a senha, trocar e criar conta com convite.

A senha nunca e guardada: so o resultado de uma conta de mao unica (scrypt, com um
"sal" sorteado). Para conferir, o programa refaz a conta e compara. Assim, quem
ler o banco nao descobre a senha de ninguem.
"""

import getpass
import hashlib
import hmac
import re
import secrets

from app import armazem

MINIMO_DA_SENHA = 10
MAXIMO_DA_SENHA = 200
NOME_VALIDO = re.compile(r"\w[\w .-]{1,39}")


class ContaRecusada(Exception):
    """A mensagem diz a pessoa o que corrigir."""


class SenhaAtualErrada(ContaRecusada):
    """Conta como tentativa de adivinhar a senha; os outros erros nao."""


def nome_padrao(nome):
    return nome.strip().casefold()


def _derivar(senha, sal):
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=2**14, r=8, p=1).hex()


def hash_da_senha(senha):
    sal = secrets.token_bytes(16)
    return f"{sal.hex()}${_derivar(senha, sal)}"


def senha_confere(senha, guardado):
    sal, separador, esperado = guardado.partition("$")
    if not separador:  # contas criadas antes do cadastro pela tela: SHA-256 simples
        return hmac.compare_digest(hashlib.sha256(senha.encode("utf-8")).hexdigest(), guardado)
    return hmac.compare_digest(_derivar(senha, bytes.fromhex(sal)), esperado)


def hash_do_convite(codigo):
    """O codigo e longo e aleatorio: um hash simples basta."""
    return hashlib.sha256(codigo.strip().encode("utf-8")).hexdigest()


def hash_guardado(nome):
    """O hash da senha de um usuario ativo, ou None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute(
            "SELECT senha_hash FROM usuarios WHERE nome = %s AND desativado_em IS NULL",
            (nome,),
        ).fetchone()
    return linha[0] if linha else None


def conferir(nome, senha):
    """Devolve o hash se nome e senha conferem; senao, None."""
    guardado = hash_guardado(nome)
    return guardado if guardado and senha_confere(senha, guardado) else None


def _validar(nome, senha):
    """Recusa nome ou senha fracos, dizendo o que corrigir."""
    if not NOME_VALIDO.fullmatch(nome):
        raise ContaRecusada("O usuário deve ter de 2 a 40 letras ou números.")
    if not MINIMO_DA_SENHA <= len(senha) <= MAXIMO_DA_SENHA:
        raise ContaRecusada(f"A senha precisa de pelo menos {MINIMO_DA_SENHA} caracteres.")
    if nome in senha.casefold():
        raise ContaRecusada("A senha não pode conter o nome de usuário.")


def trocar_senha(nome, atual, nova):
    """A propria pessoa troca a senha. Devolve o hash novo."""
    if not conferir(nome, atual):
        raise SenhaAtualErrada("A senha atual não confere.")
    _validar(nome, nova)
    senha_hash = hash_da_senha(nova)
    with armazem.conexao() as conexao:
        conexao.execute(
            "UPDATE usuarios SET senha_hash = %s WHERE nome = %s AND desativado_em IS NULL",
            (senha_hash, nome),
        )
    return senha_hash


def _nome_tem_dono(conexao, nome):
    """Quem tem memoria (o usuario do terminal, por exemplo) nao pode ser imitado."""
    return nome == getpass.getuser().casefold() or conexao.execute(
        "SELECT 1 FROM lembrancas WHERE lower(usuario) = %s LIMIT 1", (nome,)
    ).fetchone()


def cadastrar(nome, senha, convite):
    """Cria a conta e gasta o convite, tudo ou nada. Devolve o hash da senha."""
    nome = nome_padrao(nome)
    _validar(nome, senha)
    senha_hash = hash_da_senha(senha)
    with armazem.conexao() as conexao:  # um erro aqui dentro desfaz o gasto do convite
        gasto = conexao.execute(
            "UPDATE convites SET usado_por = %s, usado_em = now() "
            "WHERE codigo_hash = %s AND usado_em IS NULL AND expira_em > now()",
            (nome, hash_do_convite(convite)),
        )
        if not gasto.rowcount:
            raise ContaRecusada("Convite inválido, já usado ou vencido. Peça outro.")
        if _nome_tem_dono(conexao, nome) or not conexao.execute(
            "INSERT INTO usuarios (nome, senha_hash) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (nome, senha_hash),
        ).rowcount:
            raise ContaRecusada("Esse nome de usuário já está em uso.")
    return senha_hash
