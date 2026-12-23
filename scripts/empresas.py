"""Cadastra as empresas e a conexao com o banco de cada uma. So existe aqui, no PC.

empresas.bat listar
empresas.bat criar NOME HOST PORTA BANCO USUARIO SENHA_ENV [VALOR...]
      SENHA_ENV e o NOME de uma linha do .env (ex.: PG_SENHA_ACME), nunca a senha.
      VALOR so quando o banco e dividido com outra empresa: o codigo dela (ex.: o cliente_id).
empresas.bat conectar EMPRESA HOST PORTA BANCO USUARIO SENHA_ENV [VALOR...]
      o mesmo, para uma empresa que ja existe e ainda nao tem banco (criada por convite)
empresas.bat regra EMPRESA TABELA.COLUNA    onde o VALOR se aplica (ex.: "*.cliente_id")
empresas.bat testar EMPRESA                 confere a conexao e o que fica visivel
empresas.bat renomear EMPRESA NOVO_NOME
empresas.bat desativar EMPRESA              ninguem dela consulta mais; nada e apagado

O usuario do banco precisa ser so de leitura: um que possa escrever e recusado.
"""

import sys

from app import config
from app.nucleo import armazem, banco, empresas, filtros, servicos
from scripts import preparar_banco as preparo
from scripts.usuarios import _executar as executar
from scripts.usuarios import numero_da_empresa

# cada linha: o que nao pode ser verdade para o usuario do banco de uma empresa
PODERES = """
SELECT 'é superusuário ou cria bancos e usuários' FROM pg_roles
 WHERE rolname = current_user AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)
UNION ALL SELECT 'pode escrever na tabela ' || c.oid::regclass FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p', 'v', 'f') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
   AND n.nspname NOT LIKE 'pg_t%'
   AND (has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
        OR has_any_column_privilege(c.oid, 'INSERT, UPDATE'))
UNION ALL SELECT 'pode ler arquivos ou rodar programas no servidor' FROM pg_roles
 WHERE rolname IN ('pg_read_server_files', 'pg_write_server_files', 'pg_execute_server_program',
                   'pg_write_all_data') AND pg_has_role(current_user, oid, 'MEMBER')
LIMIT 3"""


def conferir_leitor(acesso):
    """Recusa um usuario de banco que consiga fazer mais do que ler."""
    if acesso.senha not in config.ler_env():
        raise SystemExit(f"Falta a linha {acesso.senha}=... no arquivo .env.")
    if poderes := [texto for (texto,) in acesso.buscar(PODERES)]:
        raise SystemExit("Esse usuário do banco não é só de leitura: " + "; ".join(poderes)
                         + ".\nCrie um que tenha apenas SELECT.")


def _conferir_conexao(host, porta, nome_do_banco, usuario, senha_env, valores):
    if nome_do_banco == armazem.NOME_BANCO or usuario == armazem.USUARIO:
        raise SystemExit("Esse é o banco do próprio Oráculo, não o de uma empresa.")
    vizinhas = executar("SELECT nome FROM empresas WHERE lower(host) = lower(%s) AND porta = %s AND banco = %s",
                        (host, porta, nome_do_banco))
    if vizinhas and not valores:
        raise SystemExit(f"Esse banco já é de {vizinhas[0][0]}. Para dividir, diga o VALOR desta empresa.")
    conferir_leitor(banco.Acesso(nome_do_banco, usuario, senha_env, host, int(porta)))


def conectar(numero, host, porta, nome_do_banco, usuario, senha_env, valores=()):
    """Liga o banco a uma empresa que ainda nao tem um."""
    _conferir_conexao(host, porta, nome_do_banco, usuario, senha_env, valores)
    if not executar(
            "UPDATE empresas SET host = %s, porta = %s, banco = %s, usuario_do_banco = %s, senha_env = %s, "
            "filtro_valores = %s WHERE id = %s AND banco IS NULL",
            (host, porta, nome_do_banco, usuario, senha_env, list(valores) or None, numero)):
        raise SystemExit("Essa empresa já tem um banco conectado.")


def criar(nome, *conexao):
    """Cadastra a empresa ja com o banco dela. Devolve o numero."""
    _conferir_conexao(*conexao[:5], valores=conexao[5] if len(conexao) > 5 else ())
    (numero,), = executar("INSERT INTO empresas (nome) VALUES (%s) RETURNING id", (nome,))
    conectar(numero, *conexao)
    return numero


def criar_regra(empresa, tabela, coluna):
    """Onde o filtro fixo da empresa se aplica. A regra anterior da mesma tabela fica no historico."""
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao, conexao.transaction():
        conexao.execute("UPDATE regras_de_filtro SET removida_em = now() WHERE empresa_id = %s "
                        "AND da_empresa AND tabela = %s AND removida_em IS NULL", (empresa, tabela))
        conexao.execute("INSERT INTO regras_de_filtro (empresa_id, da_empresa, nome, tabela, coluna) "
                        "VALUES (%s, true, %s, %s, %s)", (empresa, empresas.FILTRO_DA_EMPRESA, tabela, coluna))


def visiveis(empresa):
    """(tabelas que a empresa ve, tabelas que ficam de fora) com a conexao e as regras de hoje."""
    acesso = empresas.acesso_da_empresa(empresa)
    if acesso.bloqueio:
        raise SystemExit("Essa empresa ainda não tem banco. Use: empresas.bat conectar")
    conferir_leitor(acesso)
    return sorted(acesso.colunas), sorted(acesso.existentes - set(acesso.colunas))


def main(argumentos):
    acao, *resto = argumentos or [""]
    minimo = {"listar": 0, "criar": 6, "conectar": 6, "regra": 2, "testar": 1, "renomear": 2, "desativar": 1}
    if len(resto) < minimo.get(acao, 99):
        raise SystemExit(__doc__)
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if acao == "listar":
        for numero, nome, onde, ativa, pessoas in executar(
                "SELECT e.id, e.nome, coalesce(e.usuario_do_banco || '@' || e.host || ':' || e.porta || '/' || e.banco, 'sem banco'), "
                "e.desativada_em IS NULL, (SELECT count(*) FROM usuarios u WHERE u.empresa_id = e.id) "
                "FROM empresas e ORDER BY e.id"):
            print(f"{numero}. {nome}  ({onde}, {pessoas} conta(s){'' if ativa else ', desativada'})")
        return
    if acao in ("criar", "conectar"):
        nome, *conexao = resto[:6]
        valores = resto[6:]
        if acao == "criar":
            numero = criar(nome, *conexao, valores)
        else:
            numero = numero_da_empresa(nome)
            conectar(numero, *conexao, valores)
        print(f"Empresa {numero}: {nome}, com o banco conectado. Para criar a conta dela: usuarios.bat convite {numero}")
        if valores:
            print(f'Falta dizer onde o valor se aplica: empresas.bat regra {numero} "*.cliente_id"')
        return
    numero = numero_da_empresa(resto[0])
    if acao == "regra":
        tabela, _, coluna = resto[1].partition(".")
        if not coluna:
            raise SystemExit(f'Escreva TABELA.COLUNA, ou "{filtros.TODAS}.COLUNA" para todas as tabelas.')
        criar_regra(numero, tabela, coluna)
    if acao in ("regra", "testar"):
        dentro, fora = visiveis(numero)
        print(f"Conectou. Tabelas visíveis: {len(dentro)}. De fora: {', '.join(fora) or 'nenhuma'}")
    elif acao == "renomear":
        executar("UPDATE empresas SET nome = %s WHERE id = %s", (" ".join(resto[1:]), numero))
        print("Renomeada.")
    elif acao == "desativar":
        executar("UPDATE empresas SET desativada_em = now() WHERE id = %s", (numero,))
        print("Desativada. Nada foi apagado.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except banco.ErroBanco as erro:
        raise SystemExit(str(erro)) from None
