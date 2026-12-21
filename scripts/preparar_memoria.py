"""Cria o banco "oraculo": o que o assistente aprende e quem entra pela web.

Precisa do cluster criado pelo preparar_banco. Pode rodar de novo: nada e apagado.
Para rodar:  .venv\\Scripts\\python -m scripts.preparar_memoria
"""

from psycopg import sql

from app import armazem, servicos
from scripts import preparar_banco as preparo

ESTRUTURA = """
CREATE TABLE IF NOT EXISTS lembrancas (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario      text NOT NULL,
    tipo         text NOT NULL CHECK (tipo IN ('fato', 'jeito')),
    texto        text NOT NULL,
    criada_em    timestamptz NOT NULL DEFAULT now(),
    esquecida_em timestamptz
);
CREATE INDEX IF NOT EXISTS lembrancas_ativas
    ON lembrancas (usuario, id) WHERE esquecida_em IS NULL;
CREATE TABLE IF NOT EXISTS usuarios (
    nome          text PRIMARY KEY,
    senha_hash    text NOT NULL,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    desativado_em timestamptz
);
CREATE TABLE IF NOT EXISTS convites (
    codigo_hash text PRIMARY KEY,
    expira_em   timestamptz NOT NULL,
    usado_por   text,
    usado_em    timestamptz
);
"""
# sem DELETE, e so a data de esquecimento pode mudar: o historico fica garantido
# usuarios: o app cadastra e troca senha, mas nao remove nem reativa
# convites: o app so marca como usado; quem cria e o administrador (scripts.usuarios)
PERMISSOES = (
    "GRANT SELECT, INSERT, UPDATE (esquecida_em) ON lembrancas TO {0}; "
    "GRANT SELECT, INSERT, UPDATE (senha_hash) ON usuarios TO {0}; "
    "GRANT SELECT, UPDATE (usado_por, usado_em) ON convites TO {0}"
)


def main(nome=armazem.NOME_BANCO):
    preparo.criar_senhas()
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    preparo.criar_banco_se_faltar(nome)
    preparo.criar_usuario(armazem.USUARIO, armazem.SENHA)
    with preparo.conectar_admin(nome) as conexao:
        conexao.execute(ESTRUTURA)
        conexao.execute(sql.SQL(PERMISSOES).format(sql.Identifier(armazem.USUARIO)))
    print(f'Memória pronta no banco "{nome}".')


if __name__ == "__main__":
    main()
