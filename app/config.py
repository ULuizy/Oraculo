"""Caminhos e configuracoes. As senhas ficam no arquivo .env, fora do codigo."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_ENV = RAIZ / ".env"
PG_BIN = RAIZ / "postgres" / "pgsql" / "bin"
PG_CLUSTER = RAIZ / "dados" / "pg"  # onde o PostgreSQL guarda os dados
PG_PORTA = 5432
# nunca "localhost": o Windows tenta antes o IPv6, onde o Ollama nao escuta, e perde 2 s por chamada
ESTE_PC = "127.0.0.1"
USUARIO_LEITURA = "chat_leitura"
# False = modo quieto: aparecem so o SQL, os avisos e a resposta
MOSTRAR_PASSOS = False
# chat pela web: a tela (Vue) fica em outro repositorio, ao lado deste; "dist" e a versao montada
PROJETO_DA_TELA = RAIZ.parent / "Frontend Oraculo"
PASTA_DA_TELA = PROJETO_DA_TELA / "dist"
# o servidor so atende este computador
PORTA_WEB = 8050


def ler_env():
    """Le as linhas NOME=valor do arquivo .env."""
    if not ARQUIVO_ENV.exists():
        return {}
    linhas = ARQUIVO_ENV.read_text(encoding="utf-8").splitlines()
    return dict(linha.split("=", 1) for linha in linhas if "=" in linha)
