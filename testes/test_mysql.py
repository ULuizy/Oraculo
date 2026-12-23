"""MySQL e MariaDB de verdade: a conexao direta e a do Conector. Fica de fora se nao houver um para usar.

Baixe o .zip portatil do MySQL ou do MariaDB, extraia fora do projeto e rode, no Git Bash:
    ORACULO_MYSQL="C:/pasta/mysql-8.4.7-winx64" .venv/Scripts/python -m unittest testes.test_mysql
"""

import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pymysql

from app import config
from app.nucleo import banco, filtros
from app.nucleo.conectores import TIPOS, Destino, ErroDeConexao, ErroDeConsulta
from testes import conector_ligado, postgres_temporario
from testes.conector_ligado import CHAVE
from testes.postgres_temporario import HOST

PASTA = os.environ.get("ORACULO_MYSQL", "")
SENHA = "s'enha-\\ç"
DADOS = """
CREATE DATABASE vendas; CREATE DATABASE financeiro; CREATE DATABASE secreto; USE vendas;
CREATE TABLE vendedores (id int PRIMARY KEY, nome varchar(50), senha varchar(50));
CREATE TABLE leads (id int PRIMARY KEY, nome varchar(50), vendedor_id int, valor decimal(10,2), KEY por_nome (nome, valor),
  FOREIGN KEY (vendedor_id) REFERENCES vendedores (id));
CREATE TABLE variados (i int, n decimal(10,2), f double, t text, d date, dh datetime(6), ts timestamp NULL, h time, b blob, bt bit(3), nada int, j json);
INSERT INTO vendedores VALUES (1, 'um', 'x'), (2, 'dois', 'y');
INSERT INTO leads VALUES (1, 'lead1', 1, 10), (2, 'lead2', 2, 20.5), (3, 'lead3', 2, 30);
INSERT INTO variados VALUES (1, 1.50, 2.5, 'ção '' "x" \\\\', '2026-12-23', '2026-12-23 10:00:00.5', '2026-12-23 10:00', '-26:30:00', x'00ff', b'101', NULL, '{"a": 1}');
CREATE TABLE financeiro.contas (id int PRIMARY KEY, lead_id int, FOREIGN KEY (lead_id) REFERENCES vendas.leads (id));
CREATE TABLE secreto.x (id int);
CREATE USER 'leitor'@'%' IDENTIFIED BY 's''enha-\\\\ç'; GRANT SELECT, SHOW VIEW ON vendas.* TO 'leitor'@'%'; GRANT SELECT ON financeiro.contas TO 'leitor'@'%';
CREATE USER 'escritor'@'%' IDENTIFIED BY 's''enha-\\\\ç'; GRANT ALL ON vendas.* TO 'escritor'@'%'
"""


@unittest.skipUnless(PASTA, "sem ORACULO_MYSQL: nenhum MySQL para testar")
class TestaMySQL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        postgres_temporario.usar(cls)  # pelo certificado
        cls._ligar_mysql(Path(PASTA))
        porta, _ = conector_ligado.ligar(cls, BANCO_TIPO="mysql", BANCO_PORTA=str(cls.porta), BANCO_USUARIO="leitor", BANCO_SENHA=SENHA)
        cls.direto = Destino(HOST, cls.porta, "", "leitor", SENHA, postgres_temporario.certificado())
        cls.pelo_conector = Destino(f"https://{HOST}:{porta}/x", porta, "", "", CHAVE)
        cls.jeitos = (("mysql", cls.direto), ("conector_mysql", cls.pelo_conector))

    @classmethod
    def _ligar_mysql(cls, pasta):
        raiz = Path(tempfile.mkdtemp(prefix="oraculo_mysql_"))
        cls.addClassCleanup(shutil.rmtree, raiz, ignore_errors=True)
        with socket.socket() as livre:
            livre.bind((config.ESTE_PC, 0))
            cls.porta = livre.getsockname()[1]
        maria = (pasta / "bin" / "mariadbd.exe").exists()
        criar = [pasta / "bin" / "mariadb-install-db.exe", f"--datadir={raiz / 'd'}"] if maria else [
            pasta / "bin" / "mysqld.exe", "--no-defaults", "--initialize-insecure", f"--datadir={raiz / 'd'}"]
        subprocess.run(criar, check=True, capture_output=True, timeout=90)
        servidor = subprocess.Popen(
            [pasta / "bin" / ("mariadbd.exe" if maria else "mysqld.exe"), "--no-defaults", f"--basedir={pasta}", f"--datadir={raiz / 'd'}",
             f"--port={cls.porta}", f"--bind-address={config.ESTE_PC}", f"--ssl-cert={config.PG_CLUSTER / 'server.crt'}",
             f"--ssl-key={config.PG_CLUSTER / 'server.key'}", *([] if maria else ["--mysqlx=0"])],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.addClassCleanup(servidor.wait, 20)
        cls.addClassCleanup(servidor.kill)
        for _ in range(120):
            try:
                with pymysql.connect(host=config.ESTE_PC, port=cls.porta, user="root", autocommit=True) as conexao:
                    for comando in DADOS.split(";"):
                        conexao.cursor().execute(comando)
                return
            except pymysql.OperationalError as erro:
                if erro.args[0] != 2003:  # ainda ligando
                    raise
                time.sleep(0.25)
        raise AssertionError("o MySQL nao ligou")

    def ler(self, jeito, sql, *escolhidos):
        tipo, destino = jeito
        acesso = banco.Acesso(TIPOS[tipo], lambda: destino, ("vendas", "financeiro"), f"teste-{tipo}", escolhidos)
        with banco.usar(acesso):
            return banco.consultar(sql)

    def test_os_dois_jeitos_dao_no_mesmo(self):
        lidos = []
        for tipo, destino in self.jeitos:
            conector = TIPOS[tipo]
            with conector.sessao(destino) as conexao:
                self.assertEqual(conector.poderes(conexao), [])
                self.assertEqual(list(conector.schemas(conexao)), [("financeiro", 1), ("vendas", 3)])
                estrutura = banco.ler_estrutura(conector, conexao, ["vendas", "financeiro", "o'utro"])
                lidos.append((estrutura, conector.consultar(conexao, "SELECT * FROM vendas.variados", 5)))
        self.assertEqual(lidos[0], lidos[1])
        self.assertEqual(list(map(repr, lidos[0][1][1])), list(map(repr, lidos[1][1][1])))
        estrutura = lidos[0][0]
        self.assertNotIn("senha", estrutura.tabelas["vendas.vendedores"].colunas)
        self.assertIn(("financeiro.contas", "lead_id", "vendas.leads", "id"), [tuple(ligacao) for ligacao in estrutura.ligacoes])

    def test_o_filtro_vale_nos_dois_jeitos(self):
        so_do_um = filtros.Filtro("vendedor", ("1",), {"*": "vendedor_id", "vendas.vendedores": "id"})
        for jeito in self.jeitos:
            with self.subTest(jeito=jeito[0]):
                self.assertEqual(self.ler(jeito, "SELECT count(*) FROM leads")[1], [(3,)])
                self.assertEqual(self.ler(jeito, "SELECT nome FROM leads", so_do_um)[1], [("lead1",)])
                self.assertEqual(self.ler(jeito, "SELECT l.nome, DATE_FORMAT(NOW(), '%Y') > '2000' FROM leads l ORDER BY l.valor DESC LIMIT 1")[1], [("lead3", 1)])
                self.assertEqual(self.ler(jeito, "WITH RECURSIVE x AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM x WHERE n < 100) SELECT n FROM x")[2], True)
                for sql in ("DELETE FROM leads", "SELECT * FROM secreto.x", "SELECT senha FROM vendedores", "SELECT nao_existe FROM leads"):
                    with self.assertRaises((ErroDeConsulta, ValueError)):
                        self.ler(jeito, sql)

    def test_as_funcoes_mais_comuns_passam_e_funcionam(self):
        for funcao in (
            "NOW()", "SYSDATE()", "CURDATE()", "CURTIME()", "CURRENT_TIMESTAMP", "YEAR(dh)", "MONTH(dh)", "WEEK(dh)", "WEEKDAY(dh)", "DAYNAME(dh)",
            "MONTHNAME(dh)", "LAST_DAY(dh)", "DATE(dh)", "DATE_FORMAT(dh, '%Y-%m')", "STR_TO_DATE('2026', '%Y')", "DATE_SUB(NOW(), INTERVAL 1 MONTH)",
            "NOW() - INTERVAL 30 DAY", "DATEDIFF(NOW(), dh)", "TIMESTAMPDIFF(MONTH, dh, NOW())", "TIMEDIFF(dh, dh)", "UNIX_TIMESTAMP(dh)", "TO_DAYS(dh)",
            "EXTRACT(YEAR FROM dh)", "CONCAT_WS('-', t, i)", "GROUP_CONCAT(t ORDER BY i SEPARATOR '; ')", "SUBSTRING_INDEX(t, ' ', 1)", "INSTR(t, 'a')",
            "LPAD(i, 3, '0')", "IF(i = 1, 'a', 'b')", "IFNULL(nada, 0)", "ROUND(n, 1)", "LOG10(n)", "MOD(i, 2)", "CAST(n AS SIGNED)", "CONVERT(n, CHAR)",
            "COUNT(DISTINCT t)", "STDDEV(n)", "ROW_NUMBER() OVER (ORDER BY i)", "SUM(n) OVER (PARTITION BY t)", "REGEXP_REPLACE(t, 'x', 'y')", "FORMAT(n, 2)",
            "ADDDATE(dh, 1)", "FIELD(t, 'a')", "STRCMP(t, 'a')",
        ):
            with self.subTest(funcao=funcao):
                self.assertEqual(len(self.ler(self.jeitos[1], f"SELECT {funcao} FROM variados")[1]), 1)

    def test_mesmo_com_a_chave_e_um_usuario_que_escreve_o_conector_so_le(self):
        conector = TIPOS["conector_mysql"]
        with mock.patch.dict(os.environ, BANCO_USUARIO="escritor"):
            with conector.sessao(self.pelo_conector) as conexao:
                self.assertTrue(conector.poderes(conexao))
            for sql in ("DELETE FROM vendas.leads", "SELECT 1; DELETE FROM vendas.leads", "WITH x AS (SELECT 1 AS id) DELETE FROM vendas.leads WHERE id IN (SELECT id FROM x)",
                        "SELECT * FROM vendas.leads INTO OUTFILE 'x'", "SET SESSION TRANSACTION READ WRITE", "CREATE TABLE vendas.y (id int)",
                        "/*!50000 DELETE FROM vendas.leads */", "SHOW GRANTS; DROP TABLE vendas.leads", "COMMIT", ""):
                with self.subTest(sql=sql), self.assertRaises(ErroDeConsulta), conector.sessao(self.pelo_conector) as conexao:
                    conector.consultar(conexao, sql, 5)
        self.assertEqual(self.ler(self.jeitos[0], "SELECT count(*) FROM leads")[1], [(3,)])

    def test_senha_errada_e_certificado_que_nao_confere(self):
        for jeito, trecho in ((("mysql", Destino(HOST, self.porta, "", "leitor", "errada", self.direto.certificado)), "recusou a entrada"),
                              (("mysql", Destino("outro.nome", self.porta, "", "leitor", SENHA, self.direto.certificado)), "certificado")):
            with self.assertRaisesRegex(ErroDeConexao, trecho):
                TIPOS[jeito[0]].sessao(jeito[1]).__enter__()
        with mock.patch.dict(os.environ, BANCO_SENHA="errada"), self.assertRaisesRegex(ErroDeConexao, "o banco não abriu"):
            with TIPOS["conector_mysql"].sessao(self.pelo_conector) as conexao:
                TIPOS["conector_mysql"].schemas(conexao)

    def test_o_conector_tambem_fala_cifrado_com_o_banco(self):
        conector = TIPOS["conector_mysql"]
        with mock.patch.dict(os.environ, BANCO_SSL="sim"):
            with self.assertRaisesRegex(ErroDeConexao, "o banco não abriu"), conector.sessao(self.pelo_conector) as conexao:
                conector.schemas(conexao)  # o certificado e de banco.teste, e o endereco, o numero deste PC


if __name__ == "__main__":
    unittest.main()
