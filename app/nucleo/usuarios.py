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

import psycopg

from app.nucleo import armazem

MINIMO_DA_SENHA = 10
MAXIMO_DA_SENHA = 200
EMAIL_VALIDO = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
MAXIMO_DO_EMAIL = 254
MAXIMO_DO_APELIDO = 40
SEM_CONTA = "Não existe conta ativa com esse e-mail."
EMAIL_EM_USO = "Esse e-mail já tem conta."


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


def validar_email(email):
    """Contas novas entram pelo e-mail (as antigas, com nome simples, continuam valendo)."""
    if len(email) > MAXIMO_DO_EMAIL or not EMAIL_VALIDO.fullmatch(email):
        raise ContaRecusada("Use um e-mail, como nome@exemplo.com.")


def _validar_senha(nome, senha):
    """Recusa senha fraca, dizendo o que corrigir."""
    if not MINIMO_DA_SENHA <= len(senha) <= MAXIMO_DA_SENHA:
        raise ContaRecusada(f"A senha precisa de pelo menos {MINIMO_DA_SENHA} caracteres.")
    if nome.partition("@")[0] in senha.casefold():
        raise ContaRecusada("A senha não pode conter o seu usuário nem a parte do e-mail antes do @.")


def apelido(nome):
    """Como chamar a pessoa, ou None."""
    with armazem.conexao() as conexao:
        linha = conexao.execute("SELECT apelido FROM usuarios WHERE nome = %s", (nome,)).fetchone()
    return linha[0] if linha else None


def listar_contas():
    """As contas ativas, para o administrador escolher de quem mexer."""
    with armazem.conexao() as conexao:
        linhas = conexao.execute(
            "SELECT nome, coalesce(apelido, nome) FROM usuarios WHERE desativado_em IS NULL "
            "ORDER BY nome").fetchall()
    return [{"usuario": nome, "nome": exibicao} for nome, exibicao in linhas]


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


def redefinir_senha(nome, nova):
    """Quem decide que pode (o administrador) e o chamador. Devolve o hash novo."""
    senha_hash = hash_da_senha(nova)
    with armazem.conexao() as conexao:
        mudou = conexao.execute(
            "UPDATE usuarios SET senha_hash = %s WHERE nome = %s AND desativado_em IS NULL",
            (senha_hash, nome),
        ).rowcount
    if not mudou:
        raise ContaRecusada(SEM_CONTA)
    return senha_hash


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


def apagar_conta(nome):
    """Apaga a conta, a memoria e os papeis dela, sem volta. Quem decide que pode e o chamador."""
    with armazem.conexao() as conexao:
        try:
            conexao.execute("SELECT apagar_conta(%s)", (nome,))
        except psycopg.errors.RaiseException:
            raise ContaRecusada("Não existe conta com esse e-mail.") from None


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
    _validar_senha(nome, nova)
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


def cadastrar(nome, senha, convite):
    """Cria a conta que o convite permite e gasta o convite, tudo ou nada. Devolve o hash da senha."""
    nome = nome_padrao(nome)
    validar_email(nome)
    _validar_senha(nome, senha)
    senha_hash = hash_da_senha(senha)
    with armazem.conexao() as conexao:  # um erro aqui dentro desfaz o gasto do convite
        try:
            conexao.execute("SELECT cadastrar_com_convite(%s, %s, %s)", (hash_do_convite(convite), nome, senha_hash))
        except psycopg.errors.UniqueViolation:
            raise ContaRecusada(EMAIL_EM_USO) from None
        except psycopg.errors.RaiseException as recusa:
            raise ContaRecusada(recusa.diag.message_primary) from None
    return senha_hash
