"""Cria o banco "oraculo": o que o assistente aprende e quem entra pela web.

Precisa do cluster criado pelo preparar_banco. Pode rodar de novo: nada e apagado
(a unica forma de apagar e a funcao apagar_conta, que o administrador usa pela tela).
Para rodar:  .venv\\Scripts\\python -m scripts.preparar_memoria
"""

from psycopg import sql

from app.nucleo import armazem, servicos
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
-- apelido: como o Oraculo chama a pessoa; usuario_windows: a conta que o terminal usa
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS apelido text;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS usuario_windows text;
CREATE UNIQUE INDEX IF NOT EXISTS usuarios_do_windows
    ON usuarios (lower(usuario_windows)) WHERE usuario_windows IS NOT NULL;
-- troca o e-mail de uma conta junto com a memoria e os papeis dela, tudo ou nada; roda com
-- o poder do dono (postgres) porque o app nao pode mexer nessas colunas. Nao apaga nada.
CREATE OR REPLACE FUNCTION trocar_email(antigo text, novo text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE usuarios SET nome = novo WHERE nome = antigo AND desativado_em IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'conta nao encontrada';
    END IF;
    UPDATE lembrancas SET usuario = novo WHERE lower(usuario) = antigo;
    UPDATE papeis SET usuario = novo WHERE lower(usuario) = antigo;
    UPDATE convites SET usado_por = novo WHERE usado_por = antigo;
END $$;
REVOKE ALL ON FUNCTION trocar_email(text, text) FROM PUBLIC;
CREATE TABLE IF NOT EXISTS convites (
    codigo_hash text PRIMARY KEY,
    expira_em   timestamptz NOT NULL,
    usado_por   text,
    usado_em    timestamptz
);
CREATE TABLE IF NOT EXISTS papeis (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario      text NOT NULL,
    papel        text NOT NULL,
    concedido_em timestamptz NOT NULL DEFAULT now(),
    revogado_em  timestamptz
);
-- apaga UMA conta inteira, a pedido do administrador (pedido do usuario em 21/12/2026). O app
-- nao tem DELETE nas tabelas: so pode chamar esta funcao, que roda com o poder do dono.
-- Quem pode (administrador, nunca a propria conta nem quem tem papel) e conferido no app.
CREATE OR REPLACE FUNCTION apagar_conta(alvo text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    DELETE FROM usuarios WHERE nome = alvo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'conta nao encontrada';
    END IF;
    DELETE FROM lembrancas WHERE lower(usuario) = alvo;
    DELETE FROM papeis WHERE lower(usuario) = alvo;
    UPDATE convites SET usado_por = NULL WHERE usado_por = alvo;
END $$;
REVOKE ALL ON FUNCTION apagar_conta(text) FROM PUBLIC;
"""
# sem DELETE, e so a data de esquecimento pode mudar: o historico fica garantido
# usuarios: o app cadastra, troca a senha e o apelido; so renomeia pela funcao trocar_email
# (e nunca remove nem reativa)
# convites: o app so marca como usado; quem cria e o administrador (scripts.usuarios)
# papeis: o app so le, para ninguem se promover pelo chat
PERMISSOES = (
    "GRANT SELECT, INSERT, UPDATE (esquecida_em) ON lembrancas TO {0}; "
    "GRANT SELECT, INSERT, UPDATE (senha_hash, apelido) ON usuarios TO {0}; "
    "GRANT SELECT, UPDATE (usado_por, usado_em) ON convites TO {0}; "
    "GRANT SELECT ON papeis TO {0}; "
    "GRANT EXECUTE ON FUNCTION trocar_email(text, text) TO {0}; "
    "GRANT EXECUTE ON FUNCTION apagar_conta(text) TO {0}"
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
