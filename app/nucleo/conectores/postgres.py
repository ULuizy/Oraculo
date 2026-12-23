"""PostgreSQL (tambem Supabase, Neon, AWS RDS, Azure e parecidos)."""

import psycopg

from app.nucleo.conectores import rede
from app.nucleo.conectores.base import ESPERA_DA_CONEXAO, LIMITE_DE_TEMPO, Conector

TABELAS = "c.relkind IN ('r', 'v', 'm', 'f', 'p') AND NOT c.relispartition"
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


class Postgres(Conector):
    nome = "PostgreSQL"
    dialeto = "postgres"
    porta = 5432
    falhas = (psycopg.Error,)
    funcoes = frozenset({
        "age", "unaccent", "jsonb_agg", "json_agg", "jsonb_build_object", "json_build_object",
        "bool_and", "bool_or", "date_bin", "justify_days", "justify_hours", "justify_interval",
        "make_date", "make_timestamp", "btrim", "ltrim", "rtrim", "quote_literal", "to_number",
        "regexp_match", "regexp_matches", "regexp_split_to_array", "regexp_split_to_table",
        "string_to_array", "array_to_string", "array_length", "cardinality", "overlay", "strpos",
        "num_nonnulls", "num_nulls", "isfinite", "div", "mod", "trunc", "similarity",
        "to_json", "row_to_json", "row",
    })
    regras = """- Para procurar texto, use ILIKE. Ao ordenar do maior para o menor, ponha NULLS LAST.
- Nome com letra maiúscula ou espaço vai entre aspas duplas ("Nome").
- Limite as linhas com LIMIT."""

    def _abrir(self, destino):
        ips = rede.enderecos(destino.host, destino.porta)
        conexao = psycopg.connect(
            host=",".join([destino.host] * len(ips)), hostaddr=",".join(ips),  # o nome serve ao certificado
            port=destino.porta, dbname=destino.banco, user=destino.usuario, password=destino.senha,
            sslmode="verify-full", sslrootcert=rede.autoridades(destino.certificado),
            ssl_min_protocol_version="TLSv1.2",
            gssencmode="disable",  # seria outra cifra, que dispensa o certificado
            connect_timeout=ESPERA_DA_CONEXAO, application_name="oraculo", client_encoding="utf8",
        )
        conexao.read_only = True
        # dentro da transacao: provedores com "pooler" nao aceitam ajustes na abertura
        conexao.execute(f"SET LOCAL statement_timeout = '{LIMITE_DE_TEMPO}s'; SET LOCAL search_path = public; "
                        "SET LOCAL standard_conforming_strings = on; SET LOCAL timezone = 'America/Sao_Paulo'")
        return conexao

    def consultar(self, conexao, sql, maximo):
        # o cursor do servidor so aceita uma leitura, uma por vez, e manda so as linhas pedidas
        with conexao.cursor("oraculo") as cursor:
            cursor.execute(sql)
            linhas = cursor.fetchmany(maximo)
            return [coluna.name for coluna in cursor.description], linhas

    def cercar(self, selecao):
        return selecao.offset(0)

    def poderes(self, conexao):
        return [texto for (texto,) in self.buscar(conexao, PODERES)]

    def schemas(self, conexao):
        return self.buscar(conexao, rf"""
            SELECT n.nspname, count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE {TABELAS} AND n.nspname NOT LIKE 'pg\_%' AND n.nspname <> 'information_schema'
              AND has_schema_privilege(n.oid, 'USAGE') AND has_any_column_privilege(c.oid, 'SELECT')
            GROUP BY 1 ORDER BY 1""")

    def colunas(self, conexao, schemas):
        return self.buscar(conexao, f"""
            SELECT n.nspname, c.relname, a.attname, format_type(a.atttypid, NULL),
                   has_column_privilege(c.oid, a.attnum, 'SELECT')
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE {TABELAS} AND n.nspname = ANY(%s) AND has_schema_privilege(n.oid, 'USAGE')
            ORDER BY 1, 2, a.attnum""", [list(schemas)])

    def ligacoes(self, conexao, schemas):
        return self.buscar(conexao, """
            SELECT no.nspname, o.relname, a.attname, nd.nspname, d.relname, b.attname
            FROM pg_constraint c
            JOIN pg_class o ON o.oid = c.conrelid JOIN pg_namespace no ON no.oid = o.relnamespace
            JOIN pg_class d ON d.oid = c.confrelid JOIN pg_namespace nd ON nd.oid = d.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
            JOIN pg_attribute b ON b.attrelid = c.confrelid AND b.attnum = c.confkey[1]
            WHERE c.contype = 'f' AND cardinality(c.conkey) = 1
              AND no.nspname = ANY(%s) AND nd.nspname = ANY(%s)""", [list(schemas), list(schemas)])

    def indices(self, conexao, schemas):
        return self.buscar(conexao, """
            SELECT n.nspname, t.relname, i.indexrelid::text, a.attname
            FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid JOIN pg_namespace n ON n.oid = t.relnamespace
            CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(numero, posicao)
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.numero
            WHERE n.nspname = ANY(%s) AND NOT i.indisprimary AND i.indpred IS NULL
            ORDER BY 1, 2, i.indexrelid, k.posicao""", [list(schemas)])
