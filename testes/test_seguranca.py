"""Confere, no PostgreSQL de verdade, que o chat so le o que pode.

Precisa do PostgreSQL ligado e do banco "loja"; sem isso, os testes sao pulados.
"""

import unittest
from unittest import mock

from app import banco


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


if __name__ == "__main__":
    unittest.main()
