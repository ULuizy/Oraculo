"""SQL Server e Azure SQL.

Aqui nao existe sessao "somente leitura": a trava do lado do banco e o usuario so ter SELECT
(poderes), junto com o validador.
"""

import pytds
from pytds.tds_socket import _TdsSocket

from app.nucleo.conectores import rede
from app.nucleo.conectores.base import ESPERA_DA_CONEXAO, LIMITE_DE_TEMPO, Conector, lugares

SEM_FIM = 9223372036854775807
PODERES = """
SELECT 'é administrador do servidor' WHERE IS_SRVROLEMEMBER('sysadmin') = 1
UNION ALL SELECT 'tem no banco a permissão ' + permission_name FROM fn_my_permissions(NULL, 'DATABASE')
 WHERE permission_name NOT IN ('CONNECT', 'SELECT', 'SHOWPLAN') AND permission_name NOT LIKE 'VIEW %'
UNION ALL SELECT 'pode escrever na tabela ' + s.name + '.' + o.name FROM sys.objects o
  JOIN sys.schemas s ON s.schema_id = o.schema_id
  CROSS JOIN (VALUES ('INSERT'), ('UPDATE'), ('DELETE'), ('ALTER')) AS p(acao)
 WHERE o.type IN ('U', 'V')
   AND HAS_PERMS_BY_NAME(QUOTENAME(s.name) + '.' + QUOTENAME(o.name), 'OBJECT', p.acao) = 1"""


class _SemDesvio(_TdsSocket):
    """O servidor pode mandar conectar em outro lugar, que rede.py nao conferiu: recusamos."""

    def login(self):
        if super().login() is not None:
            raise pytds.OperationalError("the server asked to connect elsewhere")
        return None


pytds._TdsSocket = _SemDesvio  # a biblioteca nao tem opcao para isso


class SQLServer(Conector):
    nome = "SQL Server"
    dialeto = "tsql"
    porta = 1433
    falhas = (pytds.Error,)
    funcoes = frozenset({
        "choose", "count_big", "datename", "difference", "patindex", "quotename", "square", "str",
        "string_split", "stdev", "stdevp", "var", "varp", "translate", "ltrim", "rtrim", "nchar", "log10",
        "getutcdate", "sysutcdatetime", "switchoffset", "isdate", "isnumeric", "datalength",
    })
    regras = f"""- Limite as linhas com SELECT TOP n; não existe LIMIT. Para procurar texto, use LIKE; não existe ILIKE.
- ORDER BY dentro de WITH ou subconsulta só com TOP. Não existe NULLS LAST.
- Nome com espaço vai entre colchetes ([Nome]). Data de hoje: GETDATE()."""

    def _abrir(self, destino):
        conexao = pytds.connect(
            server=destino.host, port=destino.porta, database=destino.banco, user=destino.usuario,
            password=destino.senha, sock=rede.abrir(destino.host, destino.porta),
            cafile=rede.autoridades(destino.certificado), validate_host=True, enc_login_only=False,
            disable_connect_retry=True, pooling=False, autocommit=False, appname="oraculo",
            timeout=LIMITE_DE_TEMPO, login_timeout=ESPERA_DA_CONEXAO,
        )
        try:
            conexao.cursor().execute("SET QUOTED_IDENTIFIER ON; SET LOCK_TIMEOUT 5000")
        except BaseException:
            conexao.close()
            raise
        return conexao

    def consultar(self, conexao, sql, maximo):
        cursor = conexao.cursor()
        cursor.execute(f"SET ROWCOUNT {int(maximo)}")
        cursor.execute(sql)
        linhas = cursor.fetchmany(maximo)
        return [coluna[0] for coluna in cursor.description], [tuple(linha) for linha in linhas]

    def cercar(self, selecao):
        return selecao.limit(SEM_FIM)  # vira TOP, e o que vem de fora nao passa por ele

    def poderes(self, conexao):
        return [texto for (texto,) in self.buscar(conexao, PODERES)][:3]

    def schemas(self, conexao):
        return self.buscar(conexao, "SELECT TABLE_SCHEMA, COUNT(*) FROM INFORMATION_SCHEMA.TABLES "
                                    "WHERE TABLE_SCHEMA <> 'sys' GROUP BY TABLE_SCHEMA ORDER BY 1")

    def colunas(self, conexao, schemas):
        return self.buscar(conexao, "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, DATA_TYPE, 1 "
                                    f"FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA IN ({lugares(schemas)}) "
                                    "ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION", schemas)

    def ligacoes(self, conexao, schemas):
        return self.buscar(conexao, f"""
            SELECT so.name, o.name, a.name, sd.name, d.name, b.name
            FROM (SELECT constraint_object_id AS id FROM sys.foreign_key_columns
                  GROUP BY constraint_object_id HAVING COUNT(*) = 1) AS uma
            JOIN sys.foreign_key_columns c ON c.constraint_object_id = uma.id
            JOIN sys.tables o ON o.object_id = c.parent_object_id JOIN sys.schemas so ON so.schema_id = o.schema_id
            JOIN sys.tables d ON d.object_id = c.referenced_object_id JOIN sys.schemas sd ON sd.schema_id = d.schema_id
            JOIN sys.columns a ON a.object_id = o.object_id AND a.column_id = c.parent_column_id
            JOIN sys.columns b ON b.object_id = d.object_id AND b.column_id = c.referenced_column_id
            WHERE so.name IN ({lugares(schemas)}) AND sd.name IN ({lugares(schemas)})""", [*schemas, *schemas])

    def indices(self, conexao, schemas):
        return self.buscar(conexao, f"""
            SELECT s.name, t.name, i.name, a.name
            FROM sys.indexes i JOIN sys.tables t ON t.object_id = i.object_id
            JOIN sys.schemas s ON s.schema_id = t.schema_id
            JOIN sys.index_columns k ON k.object_id = i.object_id AND k.index_id = i.index_id AND k.key_ordinal > 0
            JOIN sys.columns a ON a.object_id = t.object_id AND a.column_id = k.column_id
            WHERE i.is_primary_key = 0 AND i.has_filter = 0 AND s.name IN ({lugares(schemas)})
            ORDER BY s.name, t.name, i.name, k.key_ordinal""", schemas)
