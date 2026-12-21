"""Confere, no PostgreSQL de verdade, que o chat so le o que pode.

Precisa do PostgreSQL ligado e do banco "loja"; sem isso, os testes sao pulados.
"""

import contextlib
import io
import unittest
from unittest import mock

from app import armazem, banco
from scripts import preparar_banco, preparar_memoria

BANCO_DE_TESTE = "oraculo_teste"


class TestaSeguranca(unittest.TestCase):
    def setUp(self):
        troca = mock.patch.object(banco, "NOME_BANCO", "loja")
        troca.start()
        self.addCleanup(troca.stop)
        try:
            banco.listar_tabelas()
        except banco.ErroBanco:
            self.skipTest("PostgreSQL desligado")

    def test_le(self):
        self.assertEqual(banco.consultar("SELECT count(*) FROM produtos")[1], [(5,)])

    def test_nao_altera_nem_roda_dois_comandos(self):
        for sql in (
            "DELETE FROM vendas",
            "DROP TABLE produtos",
            "SET statement_timeout = 0; SELECT 1",
        ):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                banco.consultar(sql)

    def test_conta_as_tabelas_pelo_catalogo(self):
        with mock.patch.object(banco, "NOME_BANCO", "homologacao"):
            self.assertIn("information_schema", banco.descrever_tabelas([banco.CATALOGO]))
            contagem = banco.consultar(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
            )[1][0][0]
            self.assertEqual(contagem, len(banco.listar_tabelas()))

    def test_nao_le_senhas_nem_tokens_do_banco_real(self):
        with mock.patch.object(banco, "NOME_BANCO", "homologacao"):
            for sql in (
                "SELECT password FROM accounts_usuario LIMIT 1",
                "SELECT * FROM authtoken_token LIMIT 1",
                "SELECT api_key FROM chatbot_chatconfigcliente LIMIT 1",
            ):
                with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                    banco.consultar(sql)


class TestaMemoriaNoBanco(unittest.TestCase):
    """Cria um banco so para o teste e o remove no fim."""

    @classmethod
    def setUpClass(cls):
        try:
            banco.listar_tabelas()
        except banco.ErroBanco:
            raise unittest.SkipTest("PostgreSQL desligado")
        with contextlib.redirect_stdout(io.StringIO()):
            preparar_memoria.main(BANCO_DE_TESTE)
        cls.addClassCleanup(cls._remover)

    @staticmethod
    def _remover():
        with preparar_banco.conectar_admin("postgres") as conexao:
            conexao.execute(f"DROP DATABASE {BANCO_DE_TESTE}")

    def setUp(self):
        troca = mock.patch.object(armazem, "NOME_BANCO", BANCO_DE_TESTE)
        troca.start()
        self.addCleanup(troca.stop)

    def test_esquece_sem_apagar_e_separa_por_dono(self):
        armazem.mudar(novas=[("fato", "Mora em Natal")])
        armazem.mudar(esquecer=[item.id for item in armazem.listar()])
        self.assertEqual(armazem.listar(), [])
        self.assertEqual([i.texto for i in armazem.listar(historico=True)], ["Mora em Natal"])
        with mock.patch.object(armazem, "dono", return_value="outra pessoa"):
            self.assertEqual(armazem.listar(historico=True), [])

    def test_o_app_nao_apaga_nem_reescreve_e_o_chat_nao_le(self):
        app = (BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA)
        for conexao, sql in (
            (app, "DELETE FROM lembrancas"),
            (app, "UPDATE lembrancas SET texto = 'x'"),
            ((BANCO_DE_TESTE,), "SELECT * FROM lembrancas"),
        ):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar(*conexao) as aberta:
                    aberta.execute(sql)


if __name__ == "__main__":
    unittest.main()
