"""Caminhos e configuracoes. As senhas ficam no arquivo .env, fora do codigo."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_ENV = RAIZ / ".env"
PG_BIN = RAIZ / "postgres" / "pgsql" / "bin"
PG_CLUSTER = RAIZ / "dados" / "pg"  # onde o PostgreSQL guarda os dados
PG_PORTA = 5432
USUARIO_LEITURA = "chat_leitura"
# False = modo quieto: aparecem so o SQL, os avisos e a resposta
MOSTRAR_PASSOS = False
# chat pela web: a tela fica fora do projeto; o servidor so atende este computador
PASTA_DO_FRONT = RAIZ.parent / "Frontend Oraculo"
PORTA_WEB = 8050


def ler_env():
    """Le as linhas NOME=valor do arquivo .env."""
    if not ARQUIVO_ENV.exists():
        return {}
    linhas = ARQUIVO_ENV.read_text(encoding="utf-8").splitlines()
    return dict(linha.split("=", 1) for linha in linhas if "=" in linha)
