"""Monta o PostgreSQL do projeto e restaura o dump de homologacao.

Cria o usuario "chat_leitura", que so le e nao enxerga senhas nem tokens.
Os dados da empresa nunca sao alterados pelo chat: so lidos.
Pode rodar de novo: o que ja existe e mantido e as permissoes sao refeitas.
O chat ve todas as tabelas, menos as escritas em tabelas_bloqueadas.txt.
Para rodar:  .venv\\Scripts\\python -m scripts.preparar_banco
"""

import gzip
import os
import re
import secrets
import shutil
import subprocess

from psycopg import sql

from app import config
from app.nucleo import banco, servicos

DUMP = config.RAIZ / "dados" / "dump_homologacao.sql.gz"
BLOQUEADAS = config.RAIZ / "tabelas_bloqueadas.txt"  # voce edita
RELATORIO = config.RAIZ / "dados" / "acesso_do_chat.txt"
LOG_RESTAURACAO = config.RAIZ / "dados" / "restauracao.log"
ADMIN = "postgres"
SENHAS = ("PG_SENHA_ADMIN", "PG_SENHA_LEITURA", "PG_SENHA_APP")

# Colunas que o chat NUNCA le, em qualquer tabela. Na duvida, bloqueamos.
COLUNAS_BLOQUEADAS = re.compile(
    r"passw|senha|token|secret|segredo|api_?key|(^|_)key(_|$)"
    r"|chave_(api|secreta|privada|acesso|pix)|credential|credencia|private|privad"
    r"|refresh|webhook|(^|_)hash|pwd|cookie|(^|_)otp|authorization|certificad"
    r"|json|invoice_url|^cpf$|^rg$",
    re.IGNORECASE,
)
TIPOS_BLOQUEADOS = {"json", "jsonb"}  # campo livre: pode guardar qualquer coisa


def criar_senhas():
    """Gera no .env as senhas que ainda faltam; as que ja existem ficam."""
    existentes = config.ler_env()
    novas = "".join(
        f"{nome}={secrets.token_urlsafe(18)}\n" for nome in SENHAS if nome not in existentes
    )
    if not novas:
        return
    atual = config.ARQUIVO_ENV.read_text(encoding="utf-8") if existentes else ""
    if atual and not atual.endswith("\n"):
        atual += "\n"
    config.ARQUIVO_ENV.write_text(atual + novas, encoding="utf-8")


def criar_cluster():
    """O "cluster" e a pasta onde o PostgreSQL guarda todos os bancos."""
    if (config.PG_CLUSTER / "PG_VERSION").exists():
        return
    # o initdb le a senha de um arquivo, que apagamos logo depois
    arquivo_senha = config.RAIZ / "dados" / "senha_temporaria"
    arquivo_senha.write_text(config.ler_env()["PG_SENHA_ADMIN"], encoding="utf-8")
    try:
        subprocess.run(
            [config.PG_BIN / "initdb", "-D", config.PG_CLUSTER, "-U", ADMIN,
             "--pwfile", arquivo_senha, "-E", "UTF8", "--locale=C",
             "--auth=scram-sha-256"],
            check=True,
        )
    finally:
        arquivo_senha.unlink()


def conectar_admin(nome_banco):
    conexao = banco.conectar(nome_banco, ADMIN, "PG_SENHA_ADMIN")
    conexao.autocommit = True
    return conexao


def criar_banco_se_faltar(nome):
    """Devolve True se o banco foi criado agora."""
    with conectar_admin("postgres") as conexao:
        if conexao.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone():
            return False
        conexao.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
    return True


def restaurar(nome):
    """Executa o dump (um texto SQL compactado) dentro do banco."""
    ambiente = {**os.environ, "PGPASSWORD": config.ler_env()["PG_SENHA_ADMIN"]}
    comando = [config.PG_BIN / "psql", "-h", config.ESTE_PC, "-p", str(config.PG_PORTA),
               "-U", ADMIN, "-d", nome, "-X", "-q"]
    with gzip.open(DUMP, "rb") as dump, LOG_RESTAURACAO.open("wb") as log:
        with subprocess.Popen(
            comando, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=log, env=ambiente,
        ) as psql:
            shutil.copyfileobj(dump, psql.stdin)
    with LOG_RESTAURACAO.open(encoding="utf-8", errors="replace") as log:
        return sum("ERROR:" in linha for linha in log)


def criar_usuario(nome, variavel_da_senha):
    """Cria o usuario no PostgreSQL, ou atualiza a senha se ele ja existe."""
    with conectar_admin("postgres") as conexao:
        existe = conexao.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (nome,)
        ).fetchone()
        conexao.execute(sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
            sql.SQL("ALTER" if existe else "CREATE"),
            sql.Identifier(nome),
            sql.Literal(config.ler_env()[variavel_da_senha]),
        ))


def criar_usuarios_do_chat():
    criar_usuario(config.USUARIO_LEITURA, "PG_SENHA_LEITURA")
    with conectar_admin("postgres") as conexao:
        for ajuste in ("statement_timeout = '15s'", "timezone = 'America/Sao_Paulo'",
                       "default_transaction_read_only = on"):
            conexao.execute(
                sql.SQL("ALTER ROLE {} SET " + ajuste).format(sql.Identifier(config.USUARIO_LEITURA))
            )


def ler_bloqueadas():
    """Os nomes escritos em tabelas_bloqueadas.txt (nenhum, se o arquivo nao existir)."""
    if not BLOQUEADAS.exists():
        return set()
    linhas = BLOQUEADAS.read_text(encoding="utf-8-sig").splitlines()
    return {linha.partition("#")[0].strip() for linha in linhas} - {""}


def liberar_leitura(nome_banco):
    """Da SELECT coluna por coluna em todas as tabelas, menos nas bloqueadas.

    Devolve (tabelas liberadas, tabelas bloqueadas, colunas bloqueadas).
    """
    leitor = sql.Identifier(config.USUARIO_LEITURA)
    bloqueadas = ler_bloqueadas()
    tabelas = {}
    liberadas, tabelas_fora, colunas_fora = [], [], []
    with conectar_admin(nome_banco) as conexao:
        for tabela, coluna, tipo in conexao.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' ORDER BY table_name, ordinal_position"
        ):
            tabelas.setdefault(tabela, []).append((coluna, tipo))
        conexao.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(leitor))
        for tabela, colunas in tabelas.items():
            permitidas = [
                coluna for coluna, tipo in colunas
                if tipo not in TIPOS_BLOQUEADOS and not COLUNAS_BLOQUEADAS.search(coluna)
            ]
            if tabela in bloqueadas or not permitidas:
                tabelas_fora.append(tabela)
                continue
            colunas_fora += [f"{tabela}.{c}" for c, _ in colunas if c not in permitidas]
            conexao.execute(sql.SQL("GRANT SELECT ({}) ON {} TO {}").format(
                sql.SQL(", ").join(map(sql.Identifier, permitidas)),
                sql.Identifier("public", tabela), leitor,
            ))
            liberadas.append(tabela)
    return liberadas, tabelas_fora, colunas_fora


def main():
    criar_senhas()
    criar_cluster()
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if criar_banco_se_faltar(banco.NOME_BANCO):
        print("Restaurando o dump (pode demorar alguns minutos)...", flush=True)
        print(f"Erros na restauração: {restaurar(banco.NOME_BANCO)}")
    criar_usuarios_do_chat()
    liberadas, tabelas_fora, colunas_fora = liberar_leitura(banco.NOME_BANCO)
    if not BLOQUEADAS.exists():
        print(f"Não achei {BLOQUEADAS}: nenhuma tabela foi bloqueada.")
    # um nome digitado errado deixaria a tabela aberta sem ninguem notar
    if inexistentes := sorted(ler_bloqueadas() - set(tabelas_fora)):
        print(f"ATENÇÃO: não existem neste banco: {', '.join(inexistentes)}")
    RELATORIO.write_text(
        "TABELAS BLOQUEADAS\n" + "\n".join(tabelas_fora)
        + "\n\nCOLUNAS BLOQUEADAS\n" + "\n".join(colunas_fora) + "\n",
        encoding="utf-8",
    )
    print(f"Tabelas liberadas: {len(liberadas)}; bloqueadas: {len(tabelas_fora)}; "
          f"colunas bloqueadas: {len(colunas_fora)}. Detalhes em {RELATORIO}")


if __name__ == "__main__":
    main()
