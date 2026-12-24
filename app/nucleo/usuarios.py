"""Quem pode entrar pela web: conferir a senha, trocar e criar conta (empresa nova, ou com convite).

A senha nunca e guardada: so o resultado de uma conta de mao unica (scrypt, com um
"sal" sorteado). Para conferir, o programa refaz a conta e compara. Assim, quem
ler o banco nao descobre a senha de ninguem.
"""

import getpass
import hashlib
import hmac
import re
import secrets
from functools import cache, partial

import psycopg

from app.nucleo import armazem

VERSAO_DO_HASH, VOLTAS = "v2", 5  # 5 voltas de scrypt: descobrir uma senha pelo hash custa 5 vezes mais
MINIMO_DA_SENHA = 10
MAXIMO_DA_SENHA = 200
EMAIL_VALIDO = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
MAXIMO_DO_EMAIL = 254
MAXIMO_DO_APELIDO = 40
MAXIMO_DO_NOME_DA_EMPRESA = 100
EMPRESAS_POR_HORA = 10  # no cadastro aberto, somando todo mundo: o link e publico
SEM_CONTA = "Não existe conta ativa com esse e-mail."
EMAIL_EM_USO = "Esse e-mail já tem conta."
CONFIRME_O_EMAIL = "Para apagar, digite o e-mail da conta exatamente como ele é."


class ContaRecusada(Exception):
    """A mensagem diz a pessoa o que corrigir."""


class SenhaAtualErrada(ContaRecusada):
    """Conta como tentativa de adivinhar a senha; os outros erros nao."""


def nome_padrao(nome):
    return nome.strip().casefold()


def _derivar(senha, sal, voltas):
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=2**14, r=8, p=voltas).hex()


def hash_da_senha(senha):
    sal = secrets.token_bytes(16)
    return f"{VERSAO_DO_HASH}${sal.hex()}${_derivar(senha, sal, VOLTAS)}"


def senha_confere(senha, guardado):
    partes = guardado.split("$")
    if len(partes) == 1:  # contas criadas antes do cadastro pela tela: SHA-256 simples
        return hmac.compare_digest(hashlib.sha256(senha.encode("utf-8")).hexdigest(), guardado)
    *versao, sal, esperado = partes  # sem versao: scrypt com uma volta so
    return hmac.compare_digest(_derivar(senha, bytes.fromhex(sal), VOLTAS if versao else 1), esperado)


@cache
def _hash_de_ninguem():
    return hash_da_senha("ninguem")


def conferir_e_fortalecer(senha, guardado, gravar):
    """O hash que vale, se a senha confere; senao, None. "guardado" e None quando a conta nao existe.

    Demora o mesmo nos dois casos: o tempo nao conta quem tem conta. Hash de um jeito antigo e trocado
    pelo atual nesta hora, a unica em que a senha esta aqui: gravar(antigo, novo).
    """
    confere = senha_confere(senha, guardado or _hash_de_ninguem())
    if not (guardado and confere):
        return None
    if guardado.startswith(f"{VERSAO_DO_HASH}$"):
        return guardado
    novo = hash_da_senha(senha)
    gravar(guardado, novo)
    return novo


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


def _fortalecer(nome, antigo, novo):
    with armazem.conexao() as conexao:
        conexao.execute("UPDATE usuarios SET senha_hash = %s WHERE nome = %s AND senha_hash = %s", (novo, nome, antigo))


def conferir(nome, senha):
    """Devolve o hash se nome e senha conferem; senao, None."""
    return conferir_e_fortalecer(senha, hash_guardado(nome), partial(_fortalecer, nome))


def validar_email(email):
    """Contas novas entram pelo e-mail (as antigas, com nome simples, continuam valendo)."""
    if len(email) > MAXIMO_DO_EMAIL or not EMAIL_VALIDO.fullmatch(email):
        raise ContaRecusada("Use um e-mail, como nome@exemplo.com.")


def validar_senha(nome, senha):
    """Recusa senha fraca, dizendo o que corrigir."""
    if not MINIMO_DA_SENHA <= len(senha) <= MAXIMO_DA_SENHA:
        raise ContaRecusada(f"A senha precisa de pelo menos {MINIMO_DA_SENHA} caracteres.")
    if nome.partition("@")[0] in senha.casefold():
        raise ContaRecusada("A senha não pode conter o seu usuário nem a parte do e-mail antes do @.")


def nome_da_empresa(nome):
    """O nome arrumado, ou a recusa com o que corrigir."""
    nome = " ".join(nome.split())
    if not 1 <= len(nome) <= MAXIMO_DO_NOME_DA_EMPRESA or nome.isdigit():  # no PC, um numero e o da empresa
        raise ContaRecusada(f"O nome da empresa precisa de 1 a {MAXIMO_DO_NOME_DA_EMPRESA} letras, e não pode ser só número.")
    return nome


def apelido(nome):
    """Como chamar a pessoa, ou None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute("SELECT apelido FROM usuarios WHERE nome = %s", (nome,)).fetchone()
    return linha[0] if linha else None


def mudar_apelido(nome, novo):
    """A propria pessoa muda como e chamada: dado sem importancia, so dela."""
    novo = " ".join(novo.split())
    if not 1 <= len(novo) <= MAXIMO_DO_APELIDO:
        raise ContaRecusada(f"O nome deve ter de 1 a {MAXIMO_DO_APELIDO} caracteres.")
    with armazem.conexao() as conexao:
        mudou = conexao.execute(
            "UPDATE usuarios SET apelido = %s WHERE nome = %s AND desativado_em IS NULL",
            (novo, nome),
        ).rowcount
    if not mudou:
        raise ContaRecusada(SEM_CONTA)
    return novo


def mudar_email(antigo, novo):
    """Muda o e-mail da conta; a memoria e os papeis passam juntos. Devolve o e-mail novo."""
    novo = nome_padrao(novo)
    validar_email(novo)
    with armazem.conexao() as conexao:
        if _nome_tem_dono(conexao, novo):
            raise ContaRecusada(EMAIL_EM_USO)
        try:  # a funcao do banco muda a conta, a memoria e os papeis de uma vez so
            conexao.execute("SELECT trocar_email(%s, %s)", (antigo, novo))
        except psycopg.errors.UniqueViolation:
            raise ContaRecusada(EMAIL_EM_USO) from None
        except psycopg.errors.RaiseException:
            raise ContaRecusada(SEM_CONTA) from None
    return novo


def senha_provisoria(nome):
    """Se a senha foi gerada pela empresa e ainda nao trocada: {"por", "quando"}. Senao, None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute("SELECT senha_gerada_por, senha_gerada_em FROM usuarios "
                                "WHERE nome = %s AND senha_provisoria", (nome,)).fetchone()
    return linha and {"por": linha[0], "quando": linha[1].isoformat() if linha[1] else None}


def trocar_senha(nome, atual, nova):
    """A propria pessoa troca a senha. Devolve o hash novo."""
    if not conferir(nome, atual):
        raise SenhaAtualErrada("A senha atual não confere.")
    validar_senha(nome, nova)
    if nova == atual:
        raise ContaRecusada("A senha nova precisa ser diferente da atual.")
    senha_hash = hash_da_senha(nova)
    with armazem.conexao() as conexao:
        conexao.execute(
            "UPDATE usuarios SET senha_hash = %s, senha_provisoria = false WHERE nome = %s AND desativado_em IS NULL",
            (senha_hash, nome),
        )
    return senha_hash


def _nome_tem_dono(conexao, nome):
    """Quem tem memoria ou papel (o usuario do terminal, por exemplo) nao pode ser imitado."""
    return nome == getpass.getuser().casefold() or conexao.execute(
        "SELECT 1 FROM lembrancas WHERE lower(usuario) = %(nome)s "
        "UNION ALL SELECT 1 FROM papeis WHERE lower(usuario) = %(nome)s LIMIT 1", {"nome": nome}
    ).fetchone()


def _cadastrar(funcao, *antes, nome, senha, depois=()):
    """Cria a conta por uma funcao do banco, tudo ou nada. Devolve o hash da senha."""
    nome = nome_padrao(nome)
    validar_email(nome)
    validar_senha(nome, senha)
    senha_hash = hash_da_senha(senha)
    valores = (*antes, nome, senha_hash, *depois)
    with armazem.conexao() as conexao:
        try:
            conexao.execute(f"SELECT {funcao}({', '.join(['%s'] * len(valores))})", valores)
        except psycopg.errors.UniqueViolation:
            raise ContaRecusada(EMAIL_EM_USO) from None
        except psycopg.errors.RaiseException as recusa:
            raise ContaRecusada(recusa.diag.message_primary) from None
    return senha_hash


def cadastrar_com_convite(nome, senha, convite):
    """Cria a conta que o convite permite e gasta o convite."""
    return _cadastrar("cadastrar_com_convite", hash_do_convite(convite), nome=nome, senha=senha)


def cadastrar_empresa(empresa, nome, senha):
    """O cadastro aberto: uma empresa nova e a conta Empresa dela."""
    return _cadastrar("cadastrar_empresa", nome_da_empresa(empresa), nome=nome, senha=senha, depois=(EMPRESAS_POR_HORA,))
