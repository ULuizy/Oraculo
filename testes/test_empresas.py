"""Tenta vazar dados entre empresas, passar por cima dos filtros e escrever. Tudo tem de ser barrado.

A primeira parte so precisa do validador; o resto usa o PostgreSQL de verdade, com bancos criados
num PostgreSQL temporario.
"""

import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import psycopg
import uvicorn
from sqlglot import exp

from app import config
from app.api import aplicacao, sessoes
from app.nucleo import (
    armazem, atendimento, banco, chat, cofre, conexoes, contas, decisao, empresas, filtros, gestao, internet,
    memoria, modelo, permissoes, usuarios, validador,
)
from app.nucleo.conectores import TIPOS
from scripts import preparar_banco, preparar_memoria
from scripts import usuarios as cadastro
from testes import postgres_temporario
from testes.postgres_temporario import HOST, LEITOR, SENHA_DO_LEITOR, VARIAVEL
from testes.test_seguranca import criar_conta

POSTGRES = TIPOS["postgresql"]
FONTES = {f"public.{nome}": exp.table_(nome, db="public", quoted=True) for nome in ("leads", "produtos")}
ORACULO, BANCO_A, BANCO_B = "oraculo_teste_empresas", "oraculo_teste_a", "oraculo_teste_b"
SENHA = "uma senha bem longa"
ANA, BETO, CIDA = "ana@a.com", "beto@a.com", "cida@a.com"  # empresa A: gestora e dois vendedores
ZECA, ZULU = "zeca@b.com", "zulu@b.com"  # empresa B: gestor e funcionario
CHEFE = "chefe@a.com"  # administrador do Oraculo
DADOS = """
CREATE TABLE vendedores (id int PRIMARY KEY, nome text, senha text);
CREATE TABLE leads (id int PRIMARY KEY, nome text, vendedor_id int REFERENCES vendedores, valor int);
CREATE TABLE itens (id int PRIMARY KEY, lead_id int REFERENCES leads, texto text);
CREATE TABLE metas (id int PRIMARY KEY, segredo_da_diretoria text);
CREATE TABLE "Notas" (id int PRIMARY KEY, vendedor_id int, texto text);
CREATE VIEW resumo AS SELECT vendedor_id, count(*) AS total FROM leads GROUP BY 1;
INSERT INTO vendedores VALUES (1, 'V1-{0}', 'x'), (2, 'V2-{0}', 'y');
INSERT INTO leads VALUES (1, 'lead1-{0}', 1, 10), (2, 'lead2-{0}', 2, 20), (3, 'lead3-{0}', 2, 30);
INSERT INTO itens VALUES (1, 1, 'item1-{0}'), (2, 2, 'item2-{0}');
INSERT INTO metas VALUES (1, 'meta-{0}');
INSERT INTO "Notas" VALUES (1, 1, 'nota1-{0}'), (2, 2, 'nota2-{0}');
CREATE SCHEMA financeiro;
CREATE TABLE financeiro.contas (id int PRIMARY KEY, lead_id int REFERENCES public.leads, total int);
CREATE TABLE financeiro.metas (id int PRIMARY KEY, texto text);
INSERT INTO financeiro.contas VALUES (1, 1, 100), (2, 2, 200);
CREATE SCHEMA rh;
CREATE TABLE rh.salarios (id int PRIMARY KEY, valor text);
INSERT INTO rh.salarios VALUES (1, 'salario-{0}');
GRANT USAGE ON SCHEMA financeiro, rh TO leitor_de_teste;
GRANT SELECT ON ALL TABLES IN SCHEMA public, financeiro, rh TO leitor_de_teste;
"""


class TestaValidador(unittest.TestCase):
    def test_recusa_tudo_o_que_nao_e_uma_leitura(self):
        for sql in (
            "INSERT INTO leads VALUES (1)", "UPDATE leads SET nome = 'x'", "DELETE FROM leads",
            "TRUNCATE leads", "DROP TABLE leads", "ALTER TABLE leads ADD x int", "CREATE TABLE x (a int)",
            "GRANT ALL ON leads TO public", "COPY leads TO STDOUT", "COPY leads FROM PROGRAM 'dir'",
            "SELECT 1; DELETE FROM leads", "SELECT * INTO copia FROM leads", "SET ROLE postgres",
            "WITH x AS (DELETE FROM leads RETURNING *) SELECT * FROM x",
            "WITH x AS (UPDATE leads SET nome = 'x' RETURNING *) SELECT * FROM x",
            "SELECT * FROM leads FOR UPDATE", "SELECT * FROM leads FOR SHARE", "EXPLAIN ANALYZE SELECT 1",
            "DO $$ BEGIN DELETE FROM leads; END $$", "CALL limpar()", "VACUUM", "LOCK TABLE leads",
            "BEGIN", "COMMIT; DROP TABLE leads", "MERGE INTO leads USING produtos ON true WHEN MATCHED THEN DELETE",
            "PREPARE x AS SELECT 1", "EXECUTE x", "LISTEN x", "NOTIFY x", "", ";", "isto nao e sql",
        ):
            with self.subTest(sql=sql), self.assertRaises(validador.ConsultaRecusada):
                validador.preparar(sql, POSTGRES, FONTES)

    def test_recusa_funcoes_que_leem_arquivos_ou_rodam_outro_sql(self):
        for chamada in (
            "pg_read_file('x')", "pg_ls_dir('.')", "pg_sleep(9)", "query_to_xml('select 1', true, true, '')",
            "table_to_xml('leads', true, true, '')", "database_to_xml(true, true, '')", "lo_import('x')",
            "set_config('a', 'b', false)", "current_setting('x')", "nextval('s')", "dblink('x', 'select 1')",
            "pg_terminate_backend(1)", "pg_catalog.pg_read_file('x')", "public.upper('x')", "lo_export(1, 'x')",
            "pg_stat_file('x')", "pg_get_viewdef(1)", '"pg_read_file"(\'x\')',
        ):
            for sql in (f"SELECT {chamada}", f"SELECT * FROM {chamada} AS t",
                        f"SELECT id FROM leads WHERE {chamada} IS NOT NULL",
                        f"SELECT * FROM leads, LATERAL {chamada} x",
                        f"SELECT * FROM ROWS FROM ({chamada}) AS t"):
                with self.subTest(sql=sql), self.assertRaises(validador.ConsultaRecusada):
                    validador.preparar(sql, POSTGRES, FONTES)

    def test_recusa_tabela_fora_da_lista_e_truques_para_esconder_o_nome(self):
        for sql in (
            "SELECT * FROM metas", "SELECT * FROM public.metas",
            "SELECT (SELECT max(id) FROM metas)", "SELECT 1 WHERE EXISTS (SELECT 1 FROM metas)",
            "SELECT id FROM leads UNION SELECT id FROM metas", "TABLE metas",
            "SELECT * FROM pg_catalog.pg_stats", "SELECT * FROM pg_stats", "SELECT * FROM pg_authid",
            "SELECT * FROM information_schema.role_table_grants", "SELECT * FROM outro.leads",
            "SELECT * FROM outro_banco.public.leads",
            "WITH leads AS (SELECT 1) SELECT * FROM leads",
            "SELECT * FROM leads l, oraculo_x", "SELECT * FROM leads WITH ORDINALITY",
        ):
            with self.subTest(sql=sql), self.assertRaises(validador.ConsultaRecusada):
                validador.preparar(sql, POSTGRES, FONTES)

    def test_deixa_passar_as_consultas_comuns(self):
        for sql in (
            "SELECT count(*) FROM leads", "select l.nome from LEADS as l where l.nome ilike '%a%' limit 5;",
            "WITH x AS (SELECT * FROM leads) SELECT p.nome, x.* FROM x JOIN produtos p USING (id)",
            "SELECT to_char(d, 'YYYY-MM'), sum(v) FILTER (WHERE v > 1) FROM leads GROUP BY 1 ORDER BY 2 DESC NULLS LAST",
            "SELECT date_trunc('month', now()) - interval '1 month', now()::date",
            "SELECT row_number() OVER (PARTITION BY a ORDER BY b) FROM leads",
            "SELECT DISTINCT ON (a) a, string_agg(b, ', ' ORDER BY b) FROM public.leads GROUP BY a",
            "SELECT * FROM generate_series(1, 3) AS n LEFT JOIN leads l ON l.id = n",
            "WITH RECURSIVE x AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM x WHERE n < 5) SELECT * FROM x",
            "SELECT 'DELETE FROM leads; DROP TABLE x' AS texto, 'it''s' -- DELETE",
            "SELECT unaccent(nome), age(d), jsonb_agg(nome) FROM leads GROUP BY 1, 2",
        ):
            with self.subTest(sql=sql):
                validador.preparar(sql, POSTGRES, FONTES)

    def test_o_with_nunca_se_passa_por_uma_tabela(self):
        for nome in ("pg_stats", "a" * 63 + "b"):  # o PostgreSQL corta nomes compridos
            pronto = validador.preparar(f"WITH a AS (SELECT * FROM {nome}), {nome} AS (SELECT 1) SELECT a.* FROM a", POSTGRES, FONTES)
            self.assertNotRegex(pronto, rf"FROM {nome}")  # antes do WITH dele, a citacao seria a tabela de verdade
        self.assertEqual(validador.preparar("WITH x AS (SELECT id FROM leads) SELECT x.id FROM x", POSTGRES, FONTES),
                         'WITH oraculo_x AS (SELECT id FROM "public"."leads" AS leads) SELECT x.id FROM oraculo_x AS x')

    def test_nome_repetido_em_dois_schemas_pede_para_dizer_qual(self):
        fontes = {**FONTES, "crm.leads": exp.table_("leads", db="crm", quoted=True)}
        with self.assertRaisesRegex(validador.ConsultaRecusada, "public.leads, crm.leads"):
            validador.preparar("SELECT * FROM leads", POSTGRES, fontes)
        self.assertIn('"crm"."leads" AS l', validador.preparar("SELECT * FROM crm.leads l", POSTGRES, fontes))

    def test_cada_dialeto_recusa_o_que_e_perigoso_nele(self):
        perigos = {
            "mysql": ("SELECT LOAD_FILE('/etc/passwd')", "SELECT 1 INTO OUTFILE '/tmp/x'", "SELECT SLEEP(9)", "SELECT @@version",
                      "SELECT BENCHMARK(1, 1)", "SELECT @x := 1", "SELECT * FROM leads INTO @x", "SELECT GET_LOCK('a', 1)",
                      "SELECT * FROM mysql.user", "SELECT 1; DROP TABLE leads", "SELECT * FROM leads FOR UPDATE",
                      "SELECT * FROM leads LOCK IN SHARE MODE", "SELECT EXTRACTVALUE(1, 'x')", "HANDLER leads OPEN", "SHOW TABLES"),
            "sqlserver": ("EXEC xp_cmdshell 'dir'", "SELECT * FROM OPENROWSET(BULK 'c:\\x', SINGLE_CLOB) x", "SELECT @@version",
                          "SELECT * FROM OPENQUERY(outro, 'select 1')", "SELECT * INTO copia FROM leads", "SELECT NEXT VALUE FOR s",
                          "SELECT * FROM leads WITH (TABLOCKX)", "SELECT * FROM outro.dbo.leads", "SELECT * FROM sys.sql_logins",
                          "SELECT * FROM sysobjects", "SELECT 1; DELETE FROM leads", "WAITFOR DELAY '0:0:9'",
                          "SELECT * FROM OPENDATASOURCE('a', 'b').c.d.e", "DECLARE @x int", "SELECT * FROM fn_get_sql(1)"),
        }
        for tipo, comandos in perigos.items():
            for sql in comandos:
                with self.subTest(tipo=tipo, sql=sql), self.assertRaises(validador.ConsultaRecusada):
                    validador.preparar(sql, TIPOS[tipo], FONTES)
        for tipo, sql, esperado in (
            ("mysql", "SELECT /*! LOAD_FILE('x'), */ COUNT(*) FROM leads LIMIT 5", "SELECT COUNT(*) FROM `public`.`leads` AS leads LIMIT 5"),
            ("sqlserver", "SELECT TOP 5 nome FROM leads ORDER BY id", "SELECT TOP 5 nome FROM [public].[leads] AS leads ORDER BY id"),
        ):
            with self.subTest(tipo=tipo):
                self.assertEqual(validador.preparar(sql, TIPOS[tipo], FONTES), esperado)

    def test_o_filtro_em_cada_dialeto_nao_deixa_o_valor_virar_comando(self):
        tabela = filtros.Tabela("s", "t", {"id": "int", "dono": "varchar"})
        for tipo, ruim, esperado in (
            ("postgresql", "a' OR '1'='1", "'a'' OR ''1''=''1'"), ("mysql", "a\\' OR 1=1 -- ", "'a\\\\'' OR 1=1 -- '"),
            ("sqlserver", "a' OR '1'='1", "'a'' OR ''1''=''1'"),
        ):
            conector = TIPOS[tipo]
            fonte = filtros.fontes([filtros.Filtro("x", (ruim,), {"s.t": "dono"})], {"s.t": tabela}, [], conector.cercar)["s.t"]
            with self.subTest(tipo=tipo):
                self.assertIn(esperado, fonte.sql(dialect=conector.dialeto))
                self.assertRegex(fonte.sql(dialect=conector.dialeto), "OFFSET 0|LIMIT 18446744073709551615|TOP 9223372036854775807")
        self.assertEqual(filtros.condicao("id", "int", ("12abc",)), exp.false())  # o MySQL leria 12

    def test_a_regra_do_filtro_so_restringe(self):
        nomes = {"leads": ["id", "dono"], "itens": ["id", "lead_id"], "metas": ["id"], "paises": ["id"]}
        tabelas = {nome: filtros.Tabela("public", nome, dict.fromkeys(colunas, "text"), True) for nome, colunas in nomes.items()}

        def montar(*escolhidos):
            prontas = filtros.fontes(escolhidos, tabelas, ligacoes, POSTGRES.cercar)
            return {nome: fonte.sql(dialect="postgres") for nome, fonte in prontas.items()}

        ligacoes = [("itens", "lead_id", "leads", "id"), ("metas", "id", "paises", "id")]
        dono = filtros.Filtro("dono", ("7",), {"*": "dono", "paises": filtros.LIVRE})
        prontas = montar(dono)
        self.assertEqual(set(prontas), {"leads", "itens", "paises"})  # metas: sem caminho, bloqueada
        self.assertIn("\"dono\" IN ('7')", prontas["itens"])
        self.assertNotIn("WHERE", prontas["paises"])
        dois = montar(dono, filtros.Filtro("id", ("1",), {"leads": "id"}))
        self.assertIn(" AND ", dois["leads"])
        self.assertNotIn("paises", dois)  # o segundo filtro nao sabe restringir paises
        for ruim in (filtros.Filtro("x", (), {"leads": "dono"}), filtros.Filtro("x", ("' OR 'a'='a",), {"leads": "dono"})):
            fonte = montar(ruim)["leads"]
            self.assertTrue("FALSE" in fonte or "''' OR ''a''=''a'" in fonte, fonte)
        self.assertNotIn("leads", montar(filtros.Filtro("x", ("1",), {"leads": "sumiu"})))


def acesso_da(email):
    with armazem.como(email):
        return empresas.acesso()


def vendedor(*valores, nome="vendedor", regras=None):
    return filtros.Filtro(nome, valores, regras or {"*": "vendedor_id", "public.vendedores": "id"})


class ComDuasEmpresas(unittest.TestCase):
    """Duas empresas, cada uma com o seu banco; so o conteudo diz de quem e a linha (-A ou -B)."""

    @classmethod
    def setUpClass(cls):
        postgres_temporario.usar(cls)
        cls.addClassCleanup(cls._remover)
        cls._remover()
        troca = mock.patch.object(armazem, "NOME_BANCO", ORACULO)
        troca.start()
        cls.addClassCleanup(troca.stop)
        for nome, letra in ((BANCO_A, "A"), (BANCO_B, "B")):
            preparar_banco.criar_banco_se_faltar(nome)
            with preparar_banco.conectar_admin(nome) as conexao:
                conexao.execute(DADOS.format(letra))
        with contextlib.redirect_stdout(io.StringIO()):
            preparar_memoria.main(ORACULO)
            preparar_memoria.main(ORACULO)  # rodar de novo nao muda nada
        cls.empresa_b = cadastro.empresa_da_conta("Empresa B")
        for email, empresa in ((ANA, 1), (BETO, 1), (CIDA, 1), (CHEFE, 1), (ZECA, cls.empresa_b), (ZULU, cls.empresa_b)):
            cadastro._executar("INSERT INTO usuarios (nome, senha_hash, empresa_id) VALUES (%s, %s, %s)",
                               (email, usuarios.hash_da_senha(SENHA), empresa))
        for papel, email in (("empresa", ANA), ("empresa", ZECA), ("administrador", CHEFE)):
            cadastro.permitir(papel, email)
        for email, nome in ((ANA, BANCO_A), (ZECA, BANCO_B)):
            cls._conectar(email, nome)
        for email in (ANA, ZECA, ZULU, CHEFE):
            cadastro.liberar(email)
        with armazem.como(ANA):
            gestao.mudar_acesso(BETO, False, [vendedor("1", nome=" Vendedor ")])

    @staticmethod
    def _remover():
        armazem.fechar_conexoes()
        with preparar_banco.conectar_admin("postgres") as conexao:
            for nome in (ORACULO, BANCO_A, BANCO_B):
                conexao.execute(f"DROP DATABASE IF EXISTS {nome} WITH (FORCE)")

    @staticmethod
    def pedido(nome, **outros):
        return conexoes.Pedido(**{"tipo": "postgresql", "host": HOST, "porta": config.PG_PORTA, "banco": nome, "usuario": LEITOR,
                                  "senha": SENHA_DO_LEITOR, "certificado": postgres_temporario.certificado(), **outros})

    @classmethod
    def _conectar(cls, email, nome, schemas=("public", "financeiro"), **outros):
        with armazem.como(email):
            return conexoes.conectar(cls.pedido(nome, **outros), schemas)

    def ler(self, email, sql):
        with armazem.como(email), banco.usar(empresas.acesso()):
            return banco.consultar(sql)[1]

    def recusado(self, email, sql):
        with self.subTest(email=email, sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
            self.ler(email, sql)


class TestaEmpresas(ComDuasEmpresas):
    def test_cada_empresa_le_so_o_proprio_banco(self):
        for email, letra, outra in ((ANA, "A", "B"), (ZULU, "B", "A")):
            texto = str(self.ler(email, 'SELECT l.nome, i.texto, n.texto FROM leads l, itens i, "Notas" n'))
            self.assertIn(f"-{letra}'", texto)
            self.assertNotIn(f"-{outra}'", texto)
        self.recusado(ANA, f"SELECT * FROM {BANCO_B}.public.leads")

    def test_a_conta_sem_empresa_ou_de_empresa_desativada_nao_le_nada(self):
        with armazem.como("ninguem@x.com"), self.assertRaises(banco.ErroBanco):
            empresas.acesso()
        cadastro._executar("UPDATE empresas SET desativada_em = now() WHERE id = %s", (self.empresa_b,))
        self.addCleanup(cadastro._executar, "UPDATE empresas SET desativada_em = NULL WHERE id = %s", (self.empresa_b,))
        with armazem.como(ZULU), self.assertRaises(banco.ErroBanco):
            empresas.acesso()

    def test_esquecer_de_dizer_quem_le_nao_abre_banco_nenhum(self):
        with self.assertRaisesRegex(banco.ErroBanco, "qual empresa"):
            banco.consultar("SELECT 1")

    def test_conta_nova_nao_ve_nada_ate_o_gestor_liberar(self):
        self.recusado(CIDA, "SELECT * FROM leads")
        with armazem.como(CIDA), banco.usar(empresas.acesso()):
            self.assertEqual(banco.listar_tabelas(), [])
            self.assertEqual(chat.buscar_dados("quantos leads?"), [])  # nem chama o modelo
            self.assertIn(empresas.NAO_LIBERADO, banco.limites())

    def test_escrever_e_barrado_por_cada_trava_sozinha(self):
        for email in (ANA, BETO, ZULU):
            self.recusado(email, "DELETE FROM leads")
            self.recusado(email, "WITH x AS (DELETE FROM leads RETURNING *) SELECT * FROM x")
        for email in (ANA, ZULU):
            with armazem.como(email):
                acesso = empresas.acesso()
            with banco.usar(acesso), mock.patch.object(banco.Acesso, "preparar", lambda _, sql: sql):
                with self.subTest("sem o validador", email=email), self.assertRaises(banco.ERRO_DE_CONSULTA):
                    banco.consultar("WITH x AS (DELETE FROM leads RETURNING *) SELECT * FROM x")
            with self.subTest("so o usuario do banco", email=email), \
                    self.assertRaisesRegex(banco.ERRO_DE_CONSULTA, "permission denied"):
                with acesso.sessao() as conexao:
                    conexao.rollback()
                    conexao.read_only = False
                    conexao.execute("DELETE FROM leads")
        self.assertEqual(self.ler(ANA, "SELECT count(*) FROM leads"), [(3,)])

    def test_o_banco_da_outra_empresa_esconde_colunas_de_senha(self):
        self.assertEqual(self.ler(ZULU, "SELECT * FROM vendedores ORDER BY id"), [(1, "V1-B"), (2, "V2-B")])
        self.recusado(ZULU, "SELECT senha FROM vendedores")
        self.recusado(ZULU, "SELECT (v).senha FROM vendedores v")
        self.assertNotIn("'x'", str(self.ler(ZULU, "SELECT v FROM vendedores v")))

    def test_o_funcionario_ve_so_o_que_e_dele_de_qualquer_jeito_que_pergunte(self):
        for sql, esperado in (
            ("SELECT count(*) FROM leads", [(1,)]),
            ("SELECT count(*) FROM public.leads AS x", [(1,)]),
            ('SELECT texto FROM "Notas"', [("nota1-A",)]),
            ("SELECT texto FROM itens", [("item1-A",)]),  # pela ligacao com o lead
            ("SELECT nome FROM vendedores", [("V1-A",)]),
            ("SELECT total FROM resumo", [(1,)]),
            ("SELECT count(*) FROM leads WHERE vendedor_id = 2", [(0,)]),
            ("SELECT count(*) FROM leads WHERE vendedor_id = 1 OR true", [(1,)]),
            ("SELECT max(id) FROM (SELECT * FROM leads UNION ALL SELECT * FROM leads) t", [(1,)]),
            ("WITH t AS (SELECT * FROM leads) SELECT count(*) FROM t", [(1,)]),
            ("SELECT (SELECT count(*) FROM leads)", [(1,)]),
            ("SELECT count(*) FROM leads a CROSS JOIN leads b", [(1,)]),
            ("SELECT count(*) FROM vendedores v LEFT JOIN leads l ON l.vendedor_id <> v.id AND l.id IS NOT NULL", [(1,)]),
            ("SELECT l.nome FROM leads l JOIN itens i ON i.lead_id = l.id", [("lead1-A",)]),
            ("SELECT count(*) FROM vendedores v, LATERAL (SELECT * FROM leads) l", [(1,)]),
            ("SELECT count(*) FROM leads WHERE id IN (SELECT id FROM leads WHERE valor > 0)", [(1,)]),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(self.ler(BETO, sql), esperado)
        self.assertEqual(self.ler(ANA, "SELECT count(*) FROM leads"), [(3,)])  # a gestora ve tudo

    def test_tabela_que_o_filtro_nao_sabe_restringir_fica_bloqueada(self):
        self.recusado(BETO, "SELECT * FROM metas")
        self.recusado(BETO, "SELECT (SELECT max(segredo_da_diretoria) FROM metas) FROM leads")
        with armazem.como(BETO), banco.usar(empresas.acesso()):
            self.assertNotIn("public.metas", banco.listar_tabelas())
            self.assertNotIn("metas", banco.descrever_tabelas(["public.metas", "public.leads"]))
        for sql in ("SELECT * FROM ONLY leads", "SELECT * FROM (leads CROSS JOIN itens)", "SELECT * FROM leads TABLESAMPLE SYSTEM (100)"):
            with self.subTest(sql=sql):  # recusado ou filtrado; nunca inteiro
                try:
                    self.assertNotIn("lead2", str(self.ler(BETO, sql)))
                except banco.ERRO_DE_CONSULTA:
                    pass

    def test_a_mensagem_de_erro_nao_conta_o_valor_de_uma_linha_escondida(self):
        for sql in ("SELECT nome::int FROM leads", "SELECT * FROM leads WHERE nome::int > 0",
                    "SELECT * FROM itens i JOIN leads l ON l.nome::int = i.id"):
            with self.subTest(sql=sql):
                try:
                    self.ler(BETO, sql)
                except banco.ERRO_DE_CONSULTA as erro:
                    self.assertIn("lead1-A", str(erro))  # o dele pode aparecer
                    self.assertNotIn("lead2", str(erro))
                    self.assertNotIn("lead3", str(erro))

    def test_dois_filtros_juntos_e_valores_estranhos_nunca_ampliam(self):
        lead = filtros.Filtro("lead", ("1", "2"), {"public.leads": "id"})
        self.addCleanup(self._como, ANA, gestao.mudar_acesso, CIDA, False)
        self._como(ANA, gestao.mudar_acesso, CIDA, False, [vendedor("2"), lead])
        self.assertEqual(self.ler(CIDA, "SELECT id FROM leads"), [(2,)])
        for ruim in (vendedor("2) OR (1=1"), vendedor("2' OR '1'='1"), vendedor("abc"), vendedor(), vendedor(" "),
                     vendedor("1", nome=""), vendedor("1", regras={"public.leads": "sumiu"}), vendedor("1", regras={"sumiu": "id"}),
                     vendedor("1", regras={"public.leads": None}), vendedor("1", regras={"*": None})):
            with self.subTest(ruim=ruim), self.assertRaises(usuarios.ContaRecusada):
                self._como(ANA, gestao.mudar_acesso, CIDA, False, [ruim])
        with self.assertRaises(usuarios.ContaRecusada):  # nome repetido: um esconderia o outro
            self._como(ANA, gestao.mudar_acesso, CIDA, False, [vendedor("1"), vendedor("2")])
        self.assertEqual(self.ler(CIDA, "SELECT id FROM leads"), [(2,)])  # as recusas nao mudaram nada
        self._como(ANA, gestao.mudar_acesso, CIDA, False, [vendedor("2", regras={"public.vendedores": "id"})])
        self.assertEqual(self.ler(CIDA, "SELECT id FROM leads ORDER BY id"), [(2,), (3,)])  # so pela ligacao
        self._como(ANA, gestao.mudar_acesso, CIDA, False)
        self.recusado(CIDA, "SELECT id FROM leads")  # sem filtro: bloqueia, nao libera

    def test_o_filtro_e_de_um_funcionario_so(self):
        self.addCleanup(self._como, ANA, gestao.mudar_acesso, CIDA, False)
        self._como(ANA, gestao.mudar_acesso, CIDA, False, [vendedor("2", regras={"public.leads": "vendedor_id", "public.metas": None})])
        self.assertEqual(self.ler(CIDA, "SELECT id FROM leads ORDER BY id"), [(2,), (3,)])
        self.assertTrue(self.ler(CIDA, "SELECT * FROM metas"))  # livre so para ela
        self.recusado(BETO, "SELECT * FROM metas")  # o mesmo nome de filtro, em outra pessoa, nao mudou
        self.assertEqual(self.ler(BETO, "SELECT id FROM leads"), [(1,)])
        pessoas = {p["usuario"]: p["filtros"] for p in self._como(ANA, gestao.painel)["pessoas"]}
        self.assertEqual((pessoas[BETO][0]["nome"], pessoas[BETO][0]["valores"]), ("vendedor", ("1",)))
        self.assertEqual(pessoas[CIDA][0]["regras"], {"public.leads": "vendedor_id", "public.metas": None})
        alcance = self._como(ANA, gestao.alcance, [vendedor(regras={"public.leads": "vendedor_id", "public.metas": None})])
        self.assertIn("public.leads", alcance["filtradas"])
        self.assertEqual(alcance["livres"], ["public.metas"])
        self.assertIn("public.vendedores", alcance["bloqueadas"])
        with self.assertRaises(usuarios.ContaRecusada):
            self._como(ANA, gestao.alcance, [])

    def _como(self, email, funcao, *valores):
        with armazem.como(email):
            return funcao(*valores)

    def test_a_ia_so_enxerga_os_schemas_escolhidos(self):
        self.recusado(ANA, "SELECT * FROM rh.salarios")  # o usuario do banco le; a empresa nao escolheu
        self.recusado(ANA, "SELECT * FROM salarios")
        self.assertEqual(self.ler(ANA, "SELECT sum(c.total) FROM financeiro.contas c JOIN public.leads l ON l.id = c.lead_id"), [(300,)])
        self.assertEqual(self.ler(ANA, "SELECT financeiro.contas.total FROM financeiro.contas ORDER BY 1"), [(100,), (200,)])
        self.assertEqual(self.ler(BETO, "SELECT total FROM contas"), [(100,)])  # a ligacao vale entre schemas
        self.recusado(ANA, "SELECT * FROM metas")  # ha uma em cada schema
        self.assertEqual(self.ler(ANA, "SELECT * FROM public.metas"), [(1,)])  # "segredo" no nome: escondida
        with armazem.como(ANA), banco.usar(empresas.acesso()):
            self.assertIn("lead_id integer -> public.leads.id", banco.descrever_tabelas(["financeiro.contas"]))
            self.assertIn("financeiro: contas, metas", chat.listar_por_schema(banco.listar_tabelas()))
        for email, ve in ((ANA, {"public", "financeiro"}), (BETO, {"public", "financeiro"})):
            vistas = self.ler(email, "SELECT table_schema, table_name FROM information_schema.tables")
            self.assertEqual({schema for schema, _ in vistas}, ve)
            self.assertEqual(("public", "metas") in vistas, email == ANA)  # nem o nome do que nao pode ver
        self.assertNotIn("rh", str(self.ler(ANA, "SELECT * FROM information_schema.columns")))

    def test_uma_leitura_grande_para_no_limite(self):
        colunas, linhas, cortado = self._como(ANA, self._consultar, "SELECT n, n FROM generate_series(1, 100000) AS n;  -- muitas")
        self.assertEqual((len(colunas), len(linhas), cortado), (2, banco.MAXIMO_DE_LINHAS, True))

    def _consultar(self, sql):
        with banco.usar(empresas.acesso()):
            return banco.consultar(sql)

    def test_so_conecta_com_ssl_e_certificado_que_confere(self):
        outro, _ = postgres_temporario.criar_certificado(HOST)  # mesmo nome, assinado por outra pessoa
        for mudanca, motivo in (
            ({"certificado": ""}, "certificado"), ({"certificado": outro}, "certificado"), ({"host": "outro.teste"}, "certificado"),
            ({"certificado": "x"}, "Não entendi"), ({"certificado": "-----BEGIN PRIVATE KEY-----"}, "chave privada"),
            ({"senha": "errada"}, "recusou a entrada"), ({"banco": "nao_existe"}, "não existe"),
        ):
            with self.subTest(mudanca=str(mudanca)[:60]), self.assertRaisesRegex(Exception, motivo):
                self._como(ANA, conexoes.testar, self.pedido(BANCO_A, **mudanca))
        with acesso_da(ANA).sessao() as conexao:
            self.assertEqual(conexao.execute("SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()").fetchone(), (True, "TLSv1.3"))
        with preparar_banco.conectar_admin("postgres") as admin:
            self.addCleanup(self._ssl, "on")
            admin.execute("ALTER SYSTEM SET ssl = off")
            admin.execute("SELECT pg_reload_conf()")
        time.sleep(0.5)
        with self.assertRaisesRegex(banco.ErroBanco, "SSL, que é obrigatória"):
            self._como(ANA, conexoes.testar, self.pedido(BANCO_A))

    def _ssl(self, valor):
        with preparar_banco.conectar_admin("postgres") as admin:
            admin.execute(f"ALTER SYSTEM SET ssl = {valor}")
            admin.execute("SELECT pg_reload_conf()")
        time.sleep(0.5)

    def test_recusa_campos_estranhos_e_usuario_que_escreve(self):
        for mudanca in ({"host": "/tmp"}, {"host": "a.com,b.com"}, {"host": "a.com user=x"}, {"host": ""}, {"porta": 0}, {"tipo": "oracle"},
                        {"usuario": ""}, {"banco": ""}, {"banco": "a\nb"}, {"senha": "a\0b"}):
            with self.subTest(mudanca=mudanca), self.assertRaises(usuarios.ContaRecusada):
                self._como(ANA, conexoes.testar, self.pedido(BANCO_A, **mudanca))
        with self.assertRaisesRegex(usuarios.ContaRecusada, "mais do que ler.*superusuário"):
            self._como(ANA, conexoes.testar, self.pedido(BANCO_A, usuario="postgres", senha="senha-do-admin"))
        with preparar_banco.conectar_admin(BANCO_B) as conexao:
            conexao.execute(f"GRANT INSERT ON rh.salarios TO {LEITOR}")
            self.addCleanup(self._tirar_escrita)
            with self.assertRaisesRegex(usuarios.ContaRecusada, "pode escrever na tabela rh.salarios"):
                self._conectar(ZECA, BANCO_B)

    def _tirar_escrita(self):
        with preparar_banco.conectar_admin(BANCO_B) as conexao:
            conexao.execute(f"REVOKE INSERT ON rh.salarios FROM {LEITOR}")

    def test_so_a_conta_empresa_conecta_e_so_a_propria(self):
        for acao in (lambda: conexoes.testar(self.pedido(BANCO_A)), lambda: conexoes.conectar(self.pedido(BANCO_A), ["public"]), conexoes.desconectar):
            for email in (BETO, ZULU):
                with self.subTest(email=email), self.assertRaises(usuarios.ContaRecusada):
                    self._como(email, acao)
        self.assertEqual(self._como(ZECA, gestao.painel)["conectada"], True)
        with self.assertRaisesRegex(usuarios.ContaRecusada, "Escolha de 1"):
            self._conectar(ANA, BANCO_A, ("public", "pg_catalog"))

    def test_a_senha_fica_cifrada_e_so_abre_na_empresa_dela(self):
        guardadas = dict(cadastro._executar("SELECT empresa_id, senha_cifrada FROM conexoes WHERE desconectada_em IS NULL"))
        self.assertNotIn(SENHA_DO_LEITOR, str(guardadas))
        self.assertEqual(cofre.abrir(guardadas[1], empresas.dono_no_cofre(1)), SENHA_DO_LEITOR)
        with self.assertRaises(banco.ErroBanco):  # copiada para outra empresa, nao abre
            cofre.abrir(guardadas[1], empresas.dono_no_cofre(self.empresa_b))
        self.assertNotIn(SENHA_DO_LEITOR, str(self._como(ANA, conexoes.resumo, 1)) + repr(acesso_da(ANA).destino()))
        self.assertTrue(self._como(ANA, conexoes.testar, self.pedido(BANCO_A, senha="", certificado=""))["schemas"])
        for mudanca in ({"host": "ladrao.teste"}, {"porta": 1}, {"usuario": "outro"}, {"tipo": "mysql"}):
            with self.subTest(mudanca=mudanca), self.assertRaisesRegex(usuarios.ContaRecusada, "Digite a senha"):
                self._como(ANA, conexoes.testar, self.pedido(BANCO_A, senha="", **mudanca))

    def test_trocar_de_banco_recomeca_os_acessos_e_desconectar_apaga_a_senha(self):
        cadastro.criar("cris@c.com", "Empresa C")
        self.assertEqual(self._como("cris@c.com", gestao.painel)["conectada"], False)
        self.assertEqual(self._como("cris@c.com", gestao.estrutura), {})
        self.assertTrue(self._conectar("cris@c.com", BANCO_A))
        self._como("cris@c.com", gestao.criar_funcionario, "caio@c.com")
        self._como("cris@c.com", gestao.criar_funcionario, "cleo@c.com")
        self._como("cris@c.com", gestao.mudar_acesso, "caio@c.com", False, [vendedor("1")])
        self._como("cris@c.com", gestao.mudar_acesso, "cleo@c.com", True)
        self.assertFalse(self._conectar("cris@c.com", BANCO_A, ("public",), senha=""))  # so mudou os schemas: os filtros ficam
        self.assertEqual(self.ler("caio@c.com", "SELECT nome FROM leads"), [("lead1-A",)])
        self.recusado("cris@c.com", "SELECT * FROM financeiro.contas")
        self._como("cris@c.com", conexoes.desconectar)
        self.assertEqual(cadastro._executar("SELECT count(*) FROM conexoes c JOIN empresas e ON e.id = c.empresa_id "
                                            "WHERE e.nome = 'Empresa C' AND senha_cifrada IS NOT NULL"), [(0,)])
        with self.assertRaisesRegex(banco.ErroBanco, "ainda não conectou"):
            self.ler("cris@c.com", "SELECT 1")
        self.assertTrue(self._conectar("cris@c.com", BANCO_B))
        self.assertIn("lead1-B", str(self.ler("cris@c.com", "SELECT nome FROM leads")))
        for email in ("caio@c.com", "cleo@c.com"):
            self.recusado(email, "SELECT nome FROM leads")

    def test_o_gestor_so_manda_na_propria_empresa(self):
        nao_pode = (
            (gestao.mudar_gestor, ZULU, True), (gestao.ativar, ZULU, False), (gestao.mudar_acesso, ZULU, True),
            (contas.mudar, ZULU, "nome", "Outro"), (contas.mudar, ZULU, "email", "novo@b.com"),
            (gestao.ativar, CHEFE, False), (gestao.mudar_gestor, CHEFE, True), (contas.mudar, CHEFE, "nome", "X"),
            (contas.mudar, ZULU, "senha"), (contas.mudar, CHEFE, "senha"), (gestao.gerar_senha, ZULU), (gestao.gerar_senha, CHEFE),
            (gestao.gerar_senha, ANA), (contas.apagar, ZULU, ZULU), (contas.apagar, CHEFE, CHEFE), (contas.apagar, ANA, ANA),
            (gestao.apagar, ZULU), (gestao.apagar, CHEFE), (gestao.apagar, ANA), (contas.apagar, BETO, "outro@a.com"),
            (gestao.mudar_gestor, ANA, False), (gestao.ativar, ANA, False),
        )
        for funcao, *valores in nao_pode:
            with self.subTest(funcao=funcao.__name__, valores=valores), self.assertRaises(usuarios.ContaRecusada):
                self._como(ANA, funcao, *valores)
        self.assertEqual(self._como(ZULU, contas.mudar, ZULU, "nome", "Zulu").valor, "Zulu")
        for funcao, *valores in ((gestao.convidar,), (gestao.criar_funcionario, "x@a.com"), (gestao.mudar_gestor, BETO, True), (gestao.mudar_acesso, BETO, True),
                                 (gestao.mudar_acesso, CIDA, False, [vendedor("1")]), (gestao.ativar, CIDA, False), (gestao.gerar_senha, CIDA), (gestao.apagar, CIDA),
                                 (contas.mudar, CIDA, "senha"), (contas.apagar, CIDA, CIDA)):
            with self.subTest("funcionario", funcao=funcao.__name__), self.assertRaises(usuarios.ContaRecusada):
                self._como(BETO, funcao, *valores)
        self.assertEqual({p["usuario"] for p in self._como(ZECA, gestao.painel)["pessoas"]}, {ZECA, ZULU})

    def test_o_gestor_cuida_das_contas_da_empresa(self):
        convite = self._como(ANA, gestao.convidar)
        usuarios.cadastrar("nova@a.com", SENHA.replace("longa", "comprida"), convite)
        painel = self._como(ANA, gestao.painel)
        nova = next(p for p in painel["pessoas"] if p["usuario"] == "nova@a.com")
        self.assertEqual((nova["ve_tudo"], nova["filtros"], nova["papeis"]), (False, [], []))
        self._como(ANA, gestao.mudar_gestor, "nova@a.com", True)
        with armazem.como("nova@a.com"):
            self.assertEqual(permissoes.liberadas(), [permissoes.GERIR_EMPRESA])
        self._como(ANA, gestao.mudar_gestor, "nova@a.com", False)
        self.assertEqual(self._como(ANA, contas.mudar, "nova@a.com", "email", "novissima@a.com").conta, "novissima@a.com")
        self._como(ANA, gestao.ativar, "novissima@a.com", False)
        self.assertIsNone(usuarios.hash_guardado("novissima@a.com"))
        self._como(ANA, gestao.ativar, "novissima@a.com", True)
        self.assertIsNotNone(usuarios.hash_guardado("novissima@a.com"))

    def test_a_empresa_cria_o_funcionario_dentro_dela_e_so_funcionario(self):
        senha = self._como(ZECA, gestao.criar_funcionario, " Novo@B.com ")
        self.addCleanup(usuarios.apagar_conta, "novo@b.com")
        self.assertTrue(usuarios.conferir("novo@b.com", senha))
        self.assertEqual(usuarios.senha_provisoria("novo@b.com")["por"], ZECA)
        with armazem.como("novo@b.com"):
            self.assertEqual((armazem.papeis(), empresas.atual().id), ([], self.empresa_b))
        self.recusado("novo@b.com", "SELECT * FROM leads")
        for email, motivo in (("novo@b.com", "já tem conta"), (ANA, "já tem conta"), ("sem-arroba", "e-mail")):
            with self.subTest(email=email), self.assertRaisesRegex(usuarios.ContaRecusada, motivo):
                self._como(ZECA, gestao.criar_funcionario, email)
        with armazem.como(ANA):
            self.assertEqual(empresas.atual().id, 1)  # a conta que ja existia fica onde estava

    def test_o_gestor_apaga_a_subconta_e_so_ela(self):
        criar_conta("sai@a.com")
        criar_conta("outra@b.com", self.empresa_b)
        self.addCleanup(usuarios.apagar_conta, "outra@b.com")
        for email in ("sai@a.com", "outra@b.com"):
            with armazem.como(email):
                armazem.mudar(novas=[("fato", f"de {email}")])
        cadastro.permitir("empresa", "sai@a.com")
        with self.assertRaisesRegex(usuarios.ContaRecusada, "também é Empresa"):
            self._como(ANA, contas.apagar, "sai@a.com", "sai@a.com")
        self._como(ANA, gestao.mudar_gestor, "sai@a.com", False)
        self._como(ANA, contas.apagar, "sai@a.com", " Sai@A.com ")
        sobrou = cadastro._executar("SELECT nome FROM usuarios WHERE nome IN ('sai@a.com', 'outra@b.com') "
                                    "UNION ALL SELECT usuario FROM lembrancas WHERE usuario IN ('sai@a.com', 'outra@b.com')")
        self.assertEqual(sobrou, [("outra@b.com",), ("outra@b.com",)])

    def test_o_app_nao_escreve_direto_nas_tabelas_de_permissao(self):
        for sql in (
            "INSERT INTO papeis (usuario, papel) VALUES ('beto@a.com', 'empresa')",
            "UPDATE usuarios SET ve_tudo = true", "UPDATE usuarios SET empresa_id = 1",
            "INSERT INTO filtros_da_pessoa (usuario, nome, valores) VALUES ('beto@a.com', 'x', '{1}')",
            "UPDATE filtros_da_pessoa SET valores = '{1,2}'", "DELETE FROM filtros_da_pessoa",
            "UPDATE conexoes SET host = 'x'", "DELETE FROM conexoes", "UPDATE conexoes SET senha_cifrada = NULL, desconectada_em = now()",
            "INSERT INTO conexoes (empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, schemas) VALUES (1, 'x', 'x', 1, 'x', 'x', 'x', '{x}')",
            "SELECT empresa_do_gestor('ana@a.com')", "SELECT conferir_funcionario('ana@a.com', 'beto@a.com')",
            "UPDATE usuarios SET senha_gerada_por = 'x'", "DELETE FROM usuarios",
        ):
            with self.subTest(sql=sql), self.assertRaisesRegex(psycopg.Error, "permission denied"):
                with armazem.conectar(ORACULO, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)
        for sql in ("SELECT * FROM filtros_da_pessoa", "SELECT * FROM conexoes", "SELECT criar_convite('ana@a.com', 'x', 1)",
                    "SELECT desconectar_banco('ana@a.com')"):
            with self.subTest("leitor", sql=sql), self.assertRaises(psycopg.Error):
                with armazem.conectar(ORACULO, LEITOR, VARIAVEL) as aberta:
                    aberta.execute(sql)

    def test_trocar_o_e_mail_leva_os_filtros_e_apagar_os_tira(self):
        criar_conta("tito@a.com")
        self._como(ANA, gestao.mudar_acesso, "tito@a.com", False, [vendedor("1")])
        self._como(ANA, contas.mudar, "tito@a.com", "email", "tito2@a.com")
        self.assertEqual(self.ler("tito2@a.com", "SELECT count(*) FROM leads"), [(1,)])
        usuarios.apagar_conta("tito2@a.com")
        self.assertEqual(cadastro._executar("SELECT 1 FROM filtros_da_pessoa WHERE usuario = 'tito2@a.com'"), [])

    def test_o_nucleo_e_de_cada_empresa_e_todos_dela_veem(self):
        with tempfile.TemporaryDirectory() as pasta:
            for nome in ("ARQUIVO_ALMA", "ARQUIVO_ALMA_PADRAO", "ARQUIVO_MEMORIA", "ARQUIVO_BANCO", "PASTA_DAS_VERSOES"):
                troca = mock.patch.object(memoria, nome, Path(pasta, f"{nome}.md"))
                troca.start()
                self.addCleanup(troca.stop)
            memoria.ARQUIVO_BANCO.write_text("- dica da A", encoding="utf-8")
            with armazem.como(ZECA):
                memoria.mudar_texto("anotacoes", "- anotação da B")
                self.assertEqual((memoria.anotacoes(), memoria.dicas_do_banco()), (["anotação da B"], "(nenhuma)"))
            with armazem.como(ANA):
                self.assertEqual((memoria.anotacoes(), memoria.dicas_do_banco()), ([], "- dica da A"))
                self.assertNotIn("da B", str(memoria.retrato()))
                memoria.guardar(lembrar=["segredo da Ana"])
            memoria.ARQUIVO_ALMA_PADRAO.write_text("alma modelo", encoding="utf-8")
            memoria.ARQUIVO_ALMA.write_text("alma da A", encoding="utf-8")
            with armazem.como(ZECA):  # sem alma propria: o modelo, nunca a da outra empresa
                self.assertEqual(memoria.retrato()["alma"], "alma modelo")
                memoria.mudar_texto("alma", "alma da B")
            for email, minha, outra in ((ANA, "alma da A", "alma da B"), (BETO, "alma da A", "alma da B"),
                                        (ZECA, "alma da B", "alma da A"), (ZULU, "alma da B", "alma da A")):
                with self.subTest(email=email), armazem.como(email):  # a dona e o funcionario, igual
                    for lido in (str(memoria.retrato()), memoria.contexto()):
                        self.assertIn(minha, lido)
                        self.assertNotIn(outra, lido)
                    self.assertEqual("segredo da Ana" in str(memoria.retrato()), email == ANA)
            self.assertEqual(memoria.ler(memoria.ARQUIVO_ALMA_PADRAO), "alma modelo")

    def test_quem_ja_existia_continua_vendo_tudo_depois_da_migracao(self):
        cadastro._executar("INSERT INTO usuarios (nome, senha_hash) VALUES ('antiga@a.com', 'x')")
        with contextlib.redirect_stdout(io.StringIO()):
            preparar_memoria.main(ORACULO)
        self.assertEqual(self.ler("antiga@a.com", "SELECT count(*) FROM leads"), [(3,)])
        self.recusado(CIDA, "SELECT count(*) FROM leads")  # e ninguem mais foi liberado junto


class TestaPelaTela(ComDuasEmpresas):
    """O caminho inteiro, por HTTP, com um modelo de mentira que tenta ler o que nao deve."""

    def setUp(self):
        self.sql = "SELECT nome FROM leads ORDER BY id"
        self.lidos = []
        for alvo, nome, valor in (
            (sessoes, "SESSOES", {}), (sessoes, "SENHAS_ERRADAS", {}), (modelo, "esta_carregado", lambda: True),
            (modelo, "perguntar", self._modelo), (internet, "configurada", lambda: False),
            (modelo, "escolher_ferramentas", lambda *a, **k: [decisao.BANCO]), (memoria, "aprender", lambda _: []),
        ):
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        servidor = uvicorn.Server(uvicorn.Config(aplicacao.criar(), port=0, log_level="error"))
        linha = threading.Thread(target=servidor.run, daemon=True)
        linha.start()
        self.addCleanup(linha.join)
        self.addCleanup(setattr, servidor, "should_exit", True)
        while not servidor.started:
            time.sleep(0.01)
        self.endereco = f"http://127.0.0.1:{servidor.servers[0].sockets[0].getsockname()[1]}/api"

    def _modelo(self, instrucoes, pergunta, formato=None, ao_receber=None, **_):
        if ao_receber:
            self.lidos.append(instrucoes + pergunta)
            ao_receber(pergunta)  # repete tudo o que recebeu do banco
            return pergunta
        if "tabelas" in formato["properties"]:
            return json.dumps({"tabelas": ["leads", "metas"]})
        return json.dumps({"consultas": [self.sql]})

    def pedir(self, caminho, corpo, cookie=""):
        pedido = urllib.request.Request(self.endereco + caminho, data=json.dumps(corpo).encode(),
                                        headers={"Content-Type": "application/json", "Cookie": cookie})
        try:
            with urllib.request.urlopen(pedido, timeout=10) as resposta:
                return resposta.status, resposta.read().decode(), resposta.headers
        except urllib.error.HTTPError as erro:
            with erro:
                return erro.code, erro.read().decode(), erro.headers

    def entrar(self, email):
        status, texto, cabecalhos = self.pedir("/entrar", {"nome": email, "senha": SENHA})
        self.assertEqual(status, 200, texto)
        return cabecalhos["Set-Cookie"].split(";")[0]

    def test_perguntar_devolve_so_o_que_a_pessoa_pode(self):
        for email, dele, dos_outros in ((ANA, ("lead1-A", "lead3-A"), ("-B",)), (BETO, ("lead1-A",), ("lead2-A", "lead3-A", "-B")),
                                        (ZULU, ("lead1-B", "lead3-B"), ("-A",))):
            texto = self.pedir("/perguntar", {"pergunta": f"leads de {email}"}, self.entrar(email))[1]
            with self.subTest(email=email):
                for valor in dele:
                    self.assertIn(valor, texto)
                for valor in dos_outros:
                    self.assertNotIn(valor, texto)
                self.assertEqual("sua parte dos dados" in texto, email == BETO)
        self.assertIn("Os totais são só dessa parte", self.lidos[1])

    def test_escrita_ou_tabela_proibida_pedida_pelo_modelo_e_barrada(self):
        for sql in ("DELETE FROM leads", "SELECT * FROM metas", "SELECT pg_read_file('postgresql.conf')"):
            self.sql = sql
            texto = self.pedir("/perguntar", {"pergunta": sql}, self.entrar(BETO))[1]
            with self.subTest(sql=sql):
                self.assertIn(json.dumps(chat.CONSULTA_FALHOU), texto)
                self.assertNotIn("meta-A", texto)
        self.assertEqual(self.ler(ANA, "SELECT count(*) FROM leads"), [(3,)])

    def test_so_o_gestor_entra_na_pagina_da_empresa_e_a_memoria_continua_fechada(self):
        rotas = {"": {}, "/convite": {}, "/funcionario": {"usuario": "x@a.com"}, "/estrutura": {}, "/alcance": {"filtros": []},
                 "/mudar": {"usuario": CIDA, "campo": "nome", "valor": "X"}, "/gestor": {"usuario": BETO, "ligar": True},
                 "/situacao": {"usuario": CIDA, "ligar": False}, "/acesso": {"usuario": BETO, "ve_tudo": True},
                 "/banco": {}, "/banco/ip": {}, "/banco/desconectar": {}, "/banco/testar": self.pedido(BANCO_A)._asdict(),
                 "/banco/conectar": {**self.pedido(BANCO_A)._asdict(), "schemas": ["public"]}}
        cookie = self.entrar(BETO)
        for caminho, corpo in rotas.items():
            with self.subTest(caminho=caminho):
                self.assertEqual(self.pedir(f"/empresa{caminho}", corpo)[0], 401)
                self.assertEqual(self.pedir(f"/empresa{caminho}", corpo, cookie)[0], 403)
        gestora = self.entrar(ANA)
        for caminho, corpo in (("/admin", {}), ("/admin/conta", {"usuario": BETO}), ("/ia", {"usuario": BETO}),
                               ("/ia/memoria", {"usuario": BETO, "acao": "incluir", "texto": "x"}),
                               ("/admin/apagar", {"usuario": BETO, "confirmacao": BETO})):
            with self.subTest("gestora", caminho=caminho):
                self.assertEqual(self.pedir(caminho, corpo, gestora)[0], 403)
        for caminho, corpo in (("/situacao", {"usuario": ZULU, "ligar": False}), ("/acesso", {"usuario": ZULU, "ve_tudo": True}),
                               ("/gestor", {"usuario": ZULU, "ligar": True}), ("/mudar", {"usuario": ZULU, "campo": "nome", "valor": "X"})):
            with self.subTest("outra empresa", caminho=caminho):
                self.assertEqual(self.pedir(f"/empresa{caminho}", corpo, gestora)[0], 400)
        for antiga in ("/auditoria", "/regra"):  # retiradas
            self.assertIn(self.pedir(f"/empresa{antiga}", {}, gestora)[0], (404, 405))

    def test_a_empresa_conecta_o_banco_pela_tela_e_sem_banco_a_conversa_continua(self):
        self.addCleanup(self._conectar, ZECA, BANCO_B)
        cookie, funcionario = self.entrar(ZECA), self.entrar(ZULU)
        self.pedir("/perguntar", {"pergunta": "leads?"}, funcionario)
        self.assertEqual(self.pedir("/empresa/banco/desconectar", {}, cookie)[0], 200)
        sessao = next(s for s in sessoes.SESSOES.values() if s.usuario == ZULU)
        self.assertNotIn("lead1-B", str(sessao.historico))
        texto = self.pedir("/perguntar", {"pergunta": "me ajuda com um texto?"}, funcionario)[1]
        self.assertIn('"tipo": "fim"', texto)
        self.assertNotIn('"tipo": "aviso"', texto)  # conversa normal, sem falar de banco
        self.assertIn("ainda não conectou", self.lidos[-1])  # e o modelo sabe explicar, se pedirem dados
        dados = self.pedido(BANCO_B)._asdict()
        status, texto, _ = self.pedir("/empresa/banco/testar", dados, cookie)
        self.assertEqual((status, [s["nome"] for s in json.loads(texto)["schemas"]]), (200, ["financeiro", "public", "rh"]))
        status, texto, _ = self.pedir("/empresa/banco/testar", {**dados, "senha": "errada"}, cookie)
        self.assertEqual((status, "recusou a entrada" in json.loads(texto)["erro"]), (400, True))
        status, texto, _ = self.pedir("/empresa/banco/conectar", {**dados, "schemas": ["public"]}, cookie)
        self.assertEqual((status, json.loads(texto)["acessos_recomecaram"]), (200, False), texto)
        texto = self.pedir("/empresa/banco", {}, cookie)[1]
        self.assertEqual(json.loads(texto)["conexao"]["schemas"], ["public"])
        self.assertNotIn(SENHA_DO_LEITOR, texto)
        self.assertIn("lead3-B", self.pedir("/perguntar", {"pergunta": "leads?"}, cookie)[1])

    def test_mudar_o_acesso_vale_na_hora_e_recomeca_a_conversa(self):
        gestora, zelador = self.entrar(ANA), self.entrar(CIDA)
        self.addCleanup(self.pedir, "/empresa/acesso", {"usuario": CIDA, "ve_tudo": False}, gestora)
        self.assertIn(empresas.NAO_LIBERADO, json.loads('"' + self.pedir("/perguntar", {"pergunta": "leads?"}, zelador)[1].replace('"', '\\"').replace("\n", " ").replace("\\u", "\\u") + '"'))
        self.pedir("/empresa/acesso", {"usuario": CIDA, "ve_tudo": True}, gestora)
        self.assertIn("lead3-A", self.pedir("/perguntar", {"pergunta": "leads?"}, zelador)[1])
        status, painel, _ = self.pedir("/empresa/acesso", {"usuario": CIDA, "ve_tudo": False, "filtros": [vendedor("1")._asdict()]}, gestora)
        self.assertEqual(status, 200, painel)
        sessao = next(s for s in sessoes.SESSOES.values() if s.usuario == CIDA)
        self.assertNotIn("lead3-A", str(sessao.historico))
        self.assertNotIn("lead3-A", self.pedir("/perguntar", {"pergunta": "leads?"}, zelador)[1])

    def test_a_senha_gerada_pelo_gestor_so_serve_para_criar_outra(self):
        gestora = self.entrar(ANA)
        criar_conta("esqueceu@a.com")
        cadastro.liberar("esqueceu@a.com")
        status, texto, _ = self.pedir("/empresa/senha", {"usuario": "Esqueceu@a.com"}, gestora)
        provisoria = json.loads(texto)["senha_nova"]
        status, texto, cabecalhos = self.pedir("/entrar", {"nome": "esqueceu@a.com", "senha": provisoria})
        self.assertEqual((status, json.loads(texto)["senha_provisoria"]["por"]), (200, ANA))  # a pessoa ve quem gerou
        cookie = cabecalhos["Set-Cookie"].split(";")[0]
        for caminho, corpo in (("/perguntar", {"pergunta": "leads?"}), ("/ia", {}), ("/empresa", {}), ("/admin", {})):
            with self.subTest(caminho=caminho):  # nem conversa nem memoria com a provisoria
                self.assertEqual(self.pedir(caminho, corpo, cookie)[0], 403)
        self.assertEqual(self.pedir("/senha", {"atual": provisoria, "nova": provisoria}, cookie)[0], 400)
        self.assertEqual(self.pedir("/senha", {"atual": provisoria, "nova": SENHA}, cookie)[0], 200)
        self.assertEqual(self.pedir("/ia", {}, cookie)[0], 200)
        self.assertIsNone(json.loads(self.pedir("/entrar", {"nome": "esqueceu@a.com", "senha": SENHA})[1])["senha_provisoria"])
        self.assertEqual(self.pedir("/empresa/mudar", {"usuario": "esqueceu@a.com", "campo": "senha"}, gestora)[0], 400)
        for caminho in ("/empresa/senha", "/empresa/apagar"):
            corpo = {"usuario": ZULU, "confirmacao": ZULU}
            with self.subTest("outra empresa", caminho=caminho):
                self.assertEqual(self.pedir(caminho, corpo, gestora)[0], 400)
                self.assertEqual(self.pedir(caminho, corpo, self.entrar(BETO))[0], 403)
        self.assertEqual(self.pedir("/empresa/apagar", {"usuario": "esqueceu@a.com", "confirmacao": "x"}, gestora)[0], 400)
        self.assertEqual(self.pedir("/empresa/apagar", {"usuario": "esqueceu@a.com", "confirmacao": "esqueceu@a.com"}, gestora)[0], 200)
        self.assertEqual(self.pedir("/ia", {}, cookie)[0], 401)  # caiu na hora


if __name__ == "__main__":
    unittest.main()
