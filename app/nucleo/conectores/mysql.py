"""MySQL e MariaDB. Neles, "schema" e "banco" sao a mesma coisa."""

import re

import pymysql
from pymysql.cursors import SSCursor

from app.nucleo.conectores import rede
from app.nucleo.conectores.base import ESPERA_DA_CONEXAO, LIMITE_DE_TEMPO, Conector, lugares

DO_SISTEMA = "('mysql', 'information_schema', 'performance_schema', 'sys')"
SO_LEITURA = {"USAGE", "SELECT", "SHOW VIEW", "SHOW DATABASES"}
SEM_FIM = 18446744073709551615
# sem ANSI_QUOTES nem NO_BACKSLASH_ESCAPES: o texto entre aspas tem de ser lido como o sqlglot escreve
MODO = "ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION"


class MySQL(Conector):
    nome = "MySQL ou MariaDB"
    dialeto = "mysql"
    porta = 3306
    banco_opcional = True
    falhas = (pymysql.Error,)
    funcoes = frozenset({
        "field", "find_in_set", "format", "greatest", "least", "makedate", "maketime", "period_add",
        "period_diff", "sec_to_time", "time_to_sec", "truncate", "ltrim", "rtrim", "mod", "ucase", "lcase",
        "mid", "bit_count", "std", "any_value", "yearweek", "microsecond", "from_days", "to_seconds",
        "now", "sysdate", "weekday", "timediff", "unix_timestamp", "adddate", "subdate", "addtime", "subtime", "strcmp", "json_unquote",
    })
    regras = """- Para procurar texto, use LIKE. Não existe ILIKE, NULLS LAST nem FULL JOIN.
- Nome com espaço vai entre crases (`Nome`). Texto vai entre aspas simples.
- Limite as linhas com LIMIT."""

    def _abrir(self, destino):
        # sem dizer o banco: assim, tabela sem o nome do schema nunca funciona por acaso
        conexao = pymysql.connect(
            host=destino.host, port=destino.porta, user=destino.usuario, password=destino.senha.encode(),
            ssl=rede.contexto_ssl(destino.certificado),  # com um contexto, sem SSL ele nem manda a senha
            charset="utf8mb4", sql_mode=MODO, local_infile=False, autocommit=False,
            connect_timeout=ESPERA_DA_CONEXAO, read_timeout=LIMITE_DE_TEMPO + 5, write_timeout=LIMITE_DE_TEMPO,
            defer_connect=True,
        )
        conexao.connect(rede.abrir(destino.host, destino.porta))
        try:
            limite = (f"max_statement_time = {LIMITE_DE_TEMPO}" if "mariadb" in conexao.get_server_info().lower()
                      else f"max_execution_time = {LIMITE_DE_TEMPO * 1000}")
            for ajuste in (limite, "time_zone = '-03:00'", "TRANSACTION READ ONLY"):
                conexao.cursor().execute(f"SET SESSION {ajuste}")
            conexao.begin()
        except BaseException:
            conexao.close()
            raise
        return conexao

    def _fechar(self, conexao):
        conexao._force_close()  # o "close" leria ate o fim um resultado que paramos no meio

    def consultar(self, conexao, sql, maximo):
        conexao.cursor().execute(f"SET SESSION sql_select_limit = {int(maximo)}")
        cursor = conexao.cursor(SSCursor)
        cursor.execute(sql)
        linhas = cursor.fetchmany(maximo)
        return [coluna[0] for coluna in cursor.description], list(linhas)

    def cercar(self, selecao):
        return selecao.limit(SEM_FIM)  # com LIMIT, o MySQL nao mistura esta parte com o resto

    def poderes(self, conexao):
        achados = [f"tem a permissão {permissao}" for (permissao,) in self.buscar(conexao, """
            SELECT privilege_type FROM information_schema.user_privileges
            UNION SELECT privilege_type FROM information_schema.schema_privileges
            UNION SELECT privilege_type FROM information_schema.table_privileges
            UNION SELECT privilege_type FROM information_schema.column_privileges""")
                   if permissao.upper() not in SO_LEITURA]
        for (linha,) in self.buscar(conexao, "SHOW GRANTS"):
            if re.match(r"GRANT\s+[`'\"]", linha, re.IGNORECASE):  # o que um papel permite nao aparece aqui
                achados.append("usa um papel (role), que não consigo conferir")
            if "GRANT OPTION" in linha.upper():
                achados.append("pode dar permissões a outros")
        return achados[:3]

    def schemas(self, conexao):
        return self.buscar(conexao, "SELECT table_schema, count(*) FROM information_schema.tables "
                                    f"WHERE table_schema NOT IN {DO_SISTEMA} GROUP BY table_schema ORDER BY 1")

    def colunas(self, conexao, schemas):
        return self.buscar(conexao, "SELECT table_schema, table_name, column_name, data_type, 1 "
                                    f"FROM information_schema.columns WHERE table_schema IN ({lugares(schemas)}) "
                                    "ORDER BY table_schema, table_name, ordinal_position", schemas)

    def ligacoes(self, conexao, schemas):
        return self.buscar(conexao, f"""
            SELECT table_schema, max(table_name), max(column_name), max(referenced_table_schema),
                   max(referenced_table_name), max(referenced_column_name)
            FROM information_schema.key_column_usage
            WHERE table_schema IN ({lugares(schemas)}) AND referenced_table_schema IN ({lugares(schemas)})
            GROUP BY table_schema, table_name, constraint_name HAVING count(*) = 1""", [*schemas, *schemas])

    def indices(self, conexao, schemas):
        return self.buscar(conexao, "SELECT table_schema, table_name, index_name, column_name "
                                    f"FROM information_schema.statistics WHERE table_schema IN ({lugares(schemas)}) "
                                    "AND index_name <> 'PRIMARY' AND column_name IS NOT NULL "
                                    "ORDER BY table_schema, table_name, index_name, seq_in_index", schemas)
