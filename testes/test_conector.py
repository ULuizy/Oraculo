"""O Conector de verdade (conector/conector.py), com HTTPS, entre o Oraculo e um PostgreSQL temporario."""

import http.client
import io
import json
import os
import socket
import ssl
import subprocess
import sys
import unittest
import uuid
import zipfile
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import pytds

from app import config
from app.api.rotas import banco as rota_do_banco
from app.nucleo import armazem, banco, conexoes, filtros, gestao, usuarios, validador
from app.nucleo.conectores import TIPOS, Destino, ErroDeConexao, ErroDeConsulta, rede
from app.nucleo.conectores.sqlserver import PODERES
from testes import conector_ligado, postgres_temporario
from testes.conector_ligado import CHAVE, bancos, programa
from testes.test_empresas import ANA, BANCO_A, BETO, HOST, POSTGRES, ComDuasEmpresas, vendedor

VARIADOS = """SELECT 1::int AS i, 1.50::numeric(10,2) AS n, 2.5::float8 AS f, true AS b, NULL::int AS nada, 'ção '' "x"' AS t,
 date '2026-12-23' AS d, timestamp '2026-12-23 10:00' AS dh, timestamptz '2026-12-23 10:00+00' AS dz, time '10:30' AS h,
 interval '1 day 2 hours' AS iv, ARRAY[1,2] AS l, ARRAY['a','b'] AS lt, 'x'::name AS nome, 12345678901234::int8 AS g"""


class Impostor(BaseHTTPRequestHandler):
    """Um site qualquer no lugar do Conector."""

    def do_POST(self):
        self.server.pedidos += 1
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(self.server.status)
        if self.server.status == 302:
            self.send_header("Location", f"https://{HOST}:{self.server.vizinho}/")
        self.end_headers()
        self.wfile.write(b"<html>oi</html>")

    def log_message(self, *_):
        pass


class TestaConector(ComDuasEmpresas):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.porta, cls.registro = conector_ligado.ligar(
            cls, BANCO_TIPO="postgresql", BANCO_PORTA=str(config.PG_PORTA), BANCO_NOME=BANCO_A,
            BANCO_USUARIO=postgres_temporario.LEITOR, BANCO_SENHA=postgres_temporario.SENHA_DO_LEITOR)

    def pelo_conector(self, **outros):
        return conexoes.Pedido(**{"tipo": "conector_postgresql", "host": f"{HOST}:{self.porta}/oraculo-conector", "porta": 0, "banco": "", "usuario": "",
                                  "senha": CHAVE, **outros})

    def direto(self, corpo, chave=CHAVE, metodo="POST", **cabecalhos):
        """Fala com o Conector sem o Oraculo no meio: quem tivesse a chave."""
        ligacao = http.client.HTTPSConnection(HOST, self.porta, context=rede.contexto_ssl(""), timeout=20)
        ligacao._create_connection = lambda *_: socket.create_connection((config.ESTE_PC, self.porta), 20)
        self.addCleanup(ligacao.close)
        ligacao.request(metodo, "/", corpo if isinstance(corpo, (bytes, type(None))) else json.dumps(corpo),
                        {"Authorization": f"Bearer {chave}", **cabecalhos})
        resposta = ligacao.getresponse()
        return resposta.status, json.loads(resposta.read())

    def test_da_no_mesmo_que_a_conexao_direta(self):
        leitor = TIPOS["conector_postgresql"]
        remoto = Destino(f"https://{HOST}:{self.porta}/x", self.porta, "", "", CHAVE)
        with POSTGRES.sessao(postgres_temporario.destino(BANCO_A)) as um, leitor.sessao(remoto) as outro:
            nosso, esperado = leitor.consultar(outro, VARIADOS, 5), POSTGRES.consultar(um, VARIADOS, 5)
            self.assertEqual(nosso, esperado)
            self.assertEqual(list(map(str, nosso[1][0])), list(map(str, esperado[1][0])))  # e com a hora do Brasil
            for schemas in (["public"], ["public", "financeiro"], ["o'utro"]):
                self.assertEqual(banco.ler_estrutura(leitor, outro, schemas), banco.ler_estrutura(POSTGRES, um, schemas))
            self.assertEqual(leitor.schemas(outro), POSTGRES.schemas(um))
            self.assertEqual(leitor.poderes(outro), [])
            self.assertEqual(leitor.consultar(outro, "SELECT 1 AS x WHERE false", 5), (["x"], []))
            self.assertEqual(len(leitor.consultar(outro, "SELECT generate_series(1, 100000000)", 51)[1]), 51)

    def test_conectada_pela_tela_vale_o_filtro_de_cada_funcionario(self):
        self.addCleanup(self._voltar)
        with armazem.como(ANA):
            self.assertEqual(conexoes.testar(self.pelo_conector()), conexoes.testar(self.pedido(BANCO_A)))
            self.assertTrue(conexoes.conectar(self.pelo_conector(), ["public"]))
            resumo = conexoes.resumo(1)
            self.assertEqual((resumo["host"], resumo["nome_do_tipo"]), (f"https://{HOST}:{self.porta}/oraculo-conector", "PostgreSQL (pelo Conector)"))
            self.assertNotIn(CHAVE, str(resumo))
            gestao.mudar_acesso(BETO, False, [vendedor("1")])
            conexoes.testar(self.pelo_conector(senha=""))  # a chave guardada, so para o mesmo endereco
            for outro in ({"host": f"{HOST}:{self.porta}/outro"}, {"tipo": "postgresql", "host": HOST, "usuario": "x", "banco": "x", "porta": 5}):
                with self.assertRaisesRegex(usuarios.ContaRecusada, "Digite a"):
                    conexoes.testar(self.pelo_conector(senha="", **outro))
        self.assertEqual(self.ler(ANA, "SELECT count(*) FROM leads"), [(3,)])
        self.assertEqual(self.ler(BETO, "SELECT count(*) FROM leads"), [(1,)])
        for sql in ("DELETE FROM leads", "SELECT * FROM financeiro.contas", "SELECT senha FROM vendedores", "SELECT nao_existe FROM leads"):
            self.recusado(ANA, sql)

    def _voltar(self):
        self._conectar(ANA, BANCO_A)
        with armazem.como(ANA):
            gestao.mudar_acesso(BETO, False, [vendedor("1", nome="Vendedor")])

    def test_mesmo_com_a_chave_o_conector_so_le(self):
        for sql in ("DELETE FROM leads", "SELECT 1; DELETE FROM leads", "SELECT 1; COMMIT; DELETE FROM leads", "SELECT 1) ; DROP TABLE leads --",
                    "WITH x AS (DELETE FROM leads RETURNING *) SELECT * FROM x", "SELECT 1 INTO nova", "SELECT * FROM leads FOR UPDATE",
                    "SELECT set_config('transaction_read_only', 'off', true)", "", "COPY leads TO STDOUT"):
            with self.subTest(sql=sql):
                self.assertEqual(self.direto({"sql": sql, "maximo": 5})[0], 422)
        # tambem com um usuario do banco que poderia escrever
        with mock.patch.dict(os.environ, BANCO_USUARIO="postgres", BANCO_SENHA=postgres_temporario.ENV["PG_SENHA_ADMIN"]):
            for sql in ("WITH x AS (DELETE FROM leads RETURNING *) SELECT * FROM x", "SELECT 1; COMMIT; DELETE FROM leads",
                        "SELECT setval('s', 1) FROM (SELECT 1) x"):
                self.assertEqual(self.direto({"sql": sql, "maximo": 5})[0], 422)
            with armazem.como(ANA), self.assertRaisesRegex(usuarios.ContaRecusada, "pode mais do que ler"):
                conexoes.testar(self.pelo_conector())
        self.assertEqual(self.ler(ANA, "SELECT count(*) FROM leads"), [(3,)])

    def test_sem_a_chave_nem_abre_o_banco(self):
        with mock.patch.object(programa, "abrir_banco", side_effect=AssertionError("nao pode")):
            for chave in ("", "errada", CHAVE[:-1], "ç" * 43):
                self.assertEqual(self.direto({"sql": "SELECT 1", "maximo": 1}, chave=chave.encode().decode("latin-1"))[0], 401)
            for corpo in (b"x", b"[]", b"{}", {"sql": 1, "maximo": 1}, {"sql": "SELECT 1", "maximo": 0}, {"sql": "SELECT 1", "maximo": 10**9},
                          {"sql": "SELECT 1", "maximo": "5"}, {"sql": "a\0b", "maximo": 1}):
                with self.subTest(corpo=corpo):
                    self.assertEqual(self.direto(corpo)[0], 400)
            self.assertEqual(self.direto(b"", **{"Content-Length": "999999999"})[0], 413)
            self.assertEqual(self.direto(None, metodo="GET"), (200, {"conector": "O Conector do Oráculo está ligado."}))

    def test_cada_problema_tem_a_sua_mensagem(self):
        def falha(trecho, **outros):
            with self.subTest(trecho=trecho, **outros), armazem.como(ANA), self.assertRaisesRegex(
                    (usuarios.ContaRecusada, ErroDeConexao), trecho):
                conexoes.testar(self.pelo_conector(**outros))

        conexoes._tentativas.clear()
        self.addCleanup(conexoes._tentativas.clear)
        falha("chave não confere", senha="z" * 43)
        falha("https://", host=f"http://{HOST}/x")
        falha("chave do Conector não parece", senha="curta")
        falha("Digite a chave", senha="")
        for host in ("https://a@b.com/x", "https://b.com/x?a=1", "https://b.com/../x y", "https://", "https://b.com:99999/", "https://[::1]/"):
            falha("não parece certo", host=host)
        falha("não respondeu", host=f"{HOST}:1/x")
        with mock.patch.object(rede, "contexto_ssl", lambda _: ssl.create_default_context()):
            falha("certificado HTTPS")
        with mock.patch.dict(os.environ, BANCO_SENHA="errada"):
            falha("o banco não abriu")
        self.assertIn("password", self.registro[-2])  # o motivo so aparece no servidor da empresa
        site = ThreadingHTTPServer((config.ESTE_PC, 0), Impostor)
        site.pedidos, site.vizinho = 0, self.porta
        porta = conector_ligado.com_https(type(self), site)
        for site.status, trecho in ((404, "não parece ser o Conector .código 404"), (502, "está desligado"), (200, "não parece ser"), (302, "não parece ser")):
            falha(trecho, host=f"{HOST}:{porta}/x")
        self.assertEqual(site.pedidos, 4)
        self.assertNotIn(CHAVE, str(self.registro))

    def test_o_endereco_fica_sempre_do_mesmo_jeito(self):
        for texto in ("Site.com/oraculo-conector", " https://site.com:443/oraculo-conector "):
            self.assertEqual(conexoes._pelo_conector(self.pelo_conector(host=texto)).host, "https://site.com/oraculo-conector")

    def test_endereco_interno_e_recusado(self):
        with mock.patch.object(rede, "enderecos", side_effect=ErroDeConexao(rede.ENDERECO_INTERNO)), armazem.como(ANA), \
                self.assertRaisesRegex(ErroDeConexao, "interno"):
            conexoes.testar(self.pelo_conector(host="https://10.0.0.1/x"))

    def test_escolher_na_tela_outro_tipo_de_banco_explica_o_que_fazer(self):
        for tipo in ("conector_mysql", "conector_sqlserver"):
            with armazem.como(ANA), self.assertRaisesRegex(ErroDeConexao, "outro tipo"):
                conexoes.testar(self.pelo_conector(tipo=tipo))

    def test_sem_ssl_o_conector_so_fala_com_banco_da_propria_rede(self):
        ajustes = bancos.ler_ajustes("mysql", {"BANCO_HOST": "8.8.8.8", "BANCO_USUARIO": "x", "BANCO_SENHA": "x"})
        self.assertEqual((ajustes.porta, ajustes.ssl), (3306, False))
        with self.assertRaisesRegex(bancos.BancoFechado, "BANCO_SSL=sim"):
            bancos.abrir("mysql", ajustes)
        bancos._conferir_rede(ajustes._replace(ssl=True))
        bancos._conferir_rede(ajustes._replace(host="10.0.0.1"))

    def test_o_programa_liga_sozinho_e_explica_o_que_falta(self):
        def falta(**ambiente):
            limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("BANCO_")}
            return subprocess.run([sys.executable, config.RAIZ / "conector" / "conector.py"], env={**limpo, "PYTHONIOENCODING": "utf-8", **ambiente},
                                  capture_output=True, encoding="utf-8", timeout=20).stderr

        self.assertIn("BANCO_HOST, BANCO_USUARIO, BANCO_SENHA", falta())
        certo = {"BANCO_HOST": "x", "BANCO_USUARIO": "x", "BANCO_SENHA": "x", "BANCO_NOME": "x", "BANCO_TIPO": "mysql"}
        self.assertIn("CHAVE_DO_CONECTOR", falta(**certo, CHAVE_DO_CONECTOR="curta"))
        self.assertIn("postgresql, mysql, sqlserver", falta(**{**certo, "BANCO_TIPO": "oracle"}))
        self.assertIn("BANCO_NOME", falta(**{**certo, "BANCO_TIPO": "sqlserver", "BANCO_NOME": ""}))
        self.assertIn("BANCO_PORTA", falta(**{**certo, "BANCO_PORTA": "abc"}))

    def test_o_pacote_para_baixar_vai_completo_e_sem_segredo(self):
        pacote = zipfile.ZipFile(io.BytesIO(rota_do_banco.baixar_conector(None).body))
        self.assertEqual({n.removeprefix("oraculo-conector/") for n in pacote.namelist()}, set(rota_do_banco.ARQUIVOS_DO_CONECTOR))
        for nome in pacote.namelist():
            self.assertNotIn(b"\r", pacote.read(nome))


class SQLServerDeMentira:
    """O que a biblioteca do SQL Server mostraria. Nao ha um de verdade para testar neste PC."""

    description = [("n",), ("quando",), ("id",), ("foto",), ("hora",), ("nada",)]
    linha = (Decimal("1.50"), datetime(2026, 12, 23, 10, tzinfo=timezone(timedelta(hours=-3))), uuid.UUID(int=7), b"\0\xff", time(10, 30), None)

    def __init__(self):
        self.recebidos, self.desfeito = [], False

    def cursor(self):
        return self

    def execute(self, sql):
        if "nao_existe" in sql:
            raise pytds.ProgrammingError("Invalid column name 'nao_existe'")
        self.recebidos.append(sql)

    def fetchmany(self, maximo):
        return [self.linha][:maximo]

    def rollback(self):
        self.desfeito = True

    def close(self):
        pass


class TestaConectorDoSQLServer(unittest.TestCase):
    """Tudo, menos o banco: a trava do texto, a viagem dos valores e as consultas ao catalogo."""

    @classmethod
    def setUpClass(cls):
        postgres_temporario.usar(cls)  # so pelo certificado
        cls.porta, _ = conector_ligado.ligar(cls, BANCO_TIPO="sqlserver", BANCO_NOME="vendas", BANCO_USUARIO="leitor", BANCO_SENHA="x")
        cls.conector = TIPOS["conector_sqlserver"]

    def setUp(self):
        self.la = SQLServerDeMentira()
        troca = mock.patch.object(pytds, "connect", return_value=self.la)
        self.abrir = troca.start()
        self.addCleanup(troca.stop)

    def sessao(self):
        return self.conector.sessao(Destino(f"https://{HOST}:{self.porta}/x", self.porta, "", "", CHAVE))

    def test_os_valores_chegam_iguais_e_nada_fica_gravado(self):
        with self.sessao() as conexao:
            colunas, linhas = self.conector.consultar(conexao, "SELECT TOP 5 * FROM [dbo].[leads]", 51)
        self.assertEqual((colunas, linhas), ([nome for (nome,) in self.la.description], [self.la.linha]))
        self.assertIn("SET ROWCOUNT 51", self.la.recebidos)
        self.assertTrue(self.la.desfeito)
        self.assertIsNone(self.abrir.call_args.kwargs["cafile"])  # dentro do servidor; com BANCO_SSL=sim, cifrado e conferido:
        with mock.patch.dict(os.environ, BANCO_SSL="sim"), self.sessao() as conexao:
            self.conector.consultar(conexao, "SELECT 1", 1)
        self.assertTrue(self.abrir.call_args.kwargs["cafile"])

    def test_o_que_o_oraculo_escreve_passa_pela_trava(self):
        tabelas = {"dbo.leads": filtros.Tabela("dbo", "leads", {"id": "int", "dono": "varchar", "set": "int"})}
        fontes = filtros.fontes([filtros.Filtro("x", ("it's; DELETE",), {"dbo.leads": "dono"})], tabelas, [], self.conector.cercar)
        with self.sessao() as conexao:
            for sql in ("SELECT TOP 5 dono, COUNT(*) AS total FROM leads GROUP BY dono ORDER BY total DESC",
                        "WITH x AS (SELECT * FROM leads) SELECT DATEADD(month, -1, GETDATE()), x.[set] FROM x WHERE dono LIKE '%--delete; drop%'",
                        "SELECT id FROM leads UNION ALL SELECT id FROM leads ORDER BY id OFFSET 5 ROWS FETCH NEXT 5 ROWS ONLY"):
                self.conector.consultar(conexao, validador.preparar(sql, self.conector, fontes), 51)
            for ler in (self.conector.colunas, self.conector.ligacoes, self.conector.indices):
                ler(conexao, ["dbo", "o'utro"])
            self.conector.buscar(conexao, PODERES)
            self.conector.schemas(conexao)
        self.assertEqual(sum("IN (N'dbo', N'o''utro')" in sql for sql in self.la.recebidos), 3)

    def test_a_trava_recusa_qualquer_segundo_comando(self):
        for sql in ("DELETE FROM leads", "SELECT 1; DELETE FROM leads", "SELECT 1 DELETE FROM leads", "SELECT 1 x EXEC xp_cmdshell 'dir'",
                    "SELECT * INTO nova FROM leads", "WITH x AS (SELECT 1 a) DELETE FROM x", "SELECT 1 /*'*/ DROP TABLE leads /*'*/",
                    "SELECT 1 --'\nDELETE FROM leads --'", "SELECT '''' DELETE FROM leads", "SELECT [a]]] UPDATE leads SET a = 1", "SELECT 'a",
                    "SELECT * FROM OPENROWSET('a', 'b', 'c') leads", "SELECT 1 leads\nCOMMIT", "EXEC leads", "",
                    'SELECT "a""" TRUNCATE TABLE leads', "SELECT(1)INSERT(leads)VALUES(1)", "SHOW GRANTS"):
            with self.subTest(sql=sql), self.assertRaises(ErroDeConsulta), self.sessao() as conexao:
                self.conector.consultar(conexao, sql, 5)
        self.assertNotRegex(" ".join(self.la.recebidos), "leads|cmdshell")

    def test_erro_do_banco_volta_para_o_modelo_tentar_de_outro_jeito(self):
        with self.assertRaisesRegex(ErroDeConsulta, "nao_existe"), self.sessao() as conexao:
            self.conector.consultar(conexao, "SELECT nao_existe FROM leads", 5)


if __name__ == "__main__":
    unittest.main()
