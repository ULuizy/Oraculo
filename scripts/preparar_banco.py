"""Monta o PostgreSQL do proprio Oraculo, onde ficam contas, memorias e conexoes.

Os bancos das empresas nao passam por aqui: cada uma conecta o seu, na pagina Empresa.
Pode rodar de novo: o que ja existe e mantido.
Para rodar:  .venv\\Scripts\\python -m scripts.preparar_banco
"""

import secrets
import subprocess

from psycopg import sql

from app import config
from app.nucleo import armazem, cofre, servicos

ADMIN = "postgres"
# a chave do cofre abre as senhas dos bancos das empresas: perdeu, elas precisam conectar de novo
SEGREDOS = {"PG_SENHA_ADMIN": 18, armazem.SENHA: 18, cofre.CHAVE: 32}  # nome no .env -> bytes sorteados


def criar_senhas():
    """Gera no .env os segredos que ainda faltam; os que ja existem ficam."""
    existentes = config.ler_env()
    novas = "".join(
        f"{nome}={secrets.token_urlsafe(tamanho)}\n" for nome, tamanho in SEGREDOS.items() if nome not in existentes
    )
    if not novas:
        return
    atual = config.ARQUIVO_ENV.read_text(encoding="utf-8") if existentes else ""
    if atual and not atual.endswith("\n"):
        atual += "\n"
    config.ARQUIVO_ENV.write_text(atual + novas, encoding="utf-8")


def criar_cluster(pasta=None):
    """O "cluster" e a pasta onde o PostgreSQL guarda todos os bancos."""
    pasta = pasta or config.PG_CLUSTER
    if (pasta / "PG_VERSION").exists():
        return
    # o initdb le a senha de um arquivo, que apagamos logo depois
    pasta.parent.mkdir(parents=True, exist_ok=True)
    arquivo_senha = pasta.parent / "senha_temporaria"
    arquivo_senha.write_text(config.ler_env()["PG_SENHA_ADMIN"], encoding="utf-8")
    try:
        subprocess.run(
            [config.PG_BIN / "initdb", "-D", pasta, "-U", ADMIN,
             "--pwfile", arquivo_senha, "-E", "UTF8", "--locale=C",
             "--auth=scram-sha-256"],
            check=True, stdout=subprocess.DEVNULL,
        )
    finally:
        arquivo_senha.unlink()


def conectar_admin(nome_banco):
    conexao = armazem.conectar(nome_banco, ADMIN, "PG_SENHA_ADMIN")
    conexao.autocommit = True
    return conexao


def criar_banco_se_faltar(nome):
    """Devolve True se o banco foi criado agora."""
    with conectar_admin("postgres") as conexao:
        if conexao.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone():
            return False
        conexao.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
    return True


def criar_usuario(nome, variavel_da_senha):
    """Cria o usuario no PostgreSQL, ou atualiza a senha se ele ja existe."""
    with conectar_admin("postgres") as conexao:
        conexao.execute("SELECT pg_advisory_lock(1)")  # dois preparos ao mesmo tempo se atrapalham
        existe = conexao.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (nome,)
        ).fetchone()
        conexao.execute(sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
            sql.SQL("ALTER" if existe else "CREATE"),
            sql.Identifier(nome),
            sql.Literal(config.ler_env()[variavel_da_senha]),
        ))


def main():
    criar_senhas()
    criar_cluster()
    if not servicos.banco_ligado():
        servicos.ligar_banco()


if __name__ == "__main__":
    main()
