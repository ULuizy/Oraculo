"""Testa o CODIGO com modelo e banco de mentira (respostas fixas).

E rapido, nao precisa do Ollama nem do PostgreSQL.
Para rodar (na pasta do projeto):  .venv\\Scripts\\python -m unittest
"""

import contextlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app import banco, chat, memoria, modelo, monitor
from app.janela import Conversa, Janela
from app.tela import Tela

TABELAS = json.dumps({"tabelas": ["produtos"]})
SEM_TABELAS = json.dumps({"tabelas": []})
SQL = json.dumps({"sql": "SELECT count(*) FROM produtos"})


def modelo_de_mentira(*respostas):
    """Troca o modelo por respostas prontas, entregues na ordem."""
    return mock.patch.object(modelo, "perguntar", side_effect=respostas)


class TestaFluxo(unittest.TestCase):
    def setUp(self):
        resultado = (["count"], [(5,)], False)
        self.consultar = self._trocar(banco, "consultar", return_value=resultado)
        self._trocar(banco, "listar_tabelas", return_value=["produtos"])
        self._trocar(banco, "descrever_tabelas", return_value="produtos(id integer)")

    def _trocar(self, alvo, nome, **opcoes):
        troca = mock.patch.object(alvo, nome, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def test_pergunta_sobre_o_banco(self):
        with modelo_de_mentira(TABELAS, SQL, "São 5."):
            self.assertEqual(chat.responder("?"), "São 5.")

    def test_conversa_sem_consultar_o_banco(self):
        with modelo_de_mentira(SEM_TABELAS, "Olá!"):
            self.assertEqual(chat.responder("oi"), "Olá!")
        self.consultar.assert_not_called()

    def test_ignora_tabela_que_nao_existe(self):
        with modelo_de_mentira(json.dumps({"tabelas": ["inventada"]}), "Não achei."):
            chat.responder("?")
        self.consultar.assert_not_called()

    def test_corrige_sql_com_erro(self):
        self.consultar.side_effect = [banco.ERRO_DE_CONSULTA("x"), (["n"], [(5,)], False)]
        with modelo_de_mentira(TABELAS, SQL, SQL, "São 5."):
            self.assertEqual(chat.responder("?"), "São 5.")

    def test_desiste_quando_a_consulta_nao_funciona(self):
        self.consultar.side_effect = banco.ERRO_DE_CONSULTA("x")
        with modelo_de_mentira(TABELAS, SQL, SQL):
            with self.assertRaises(chat.ConsultaFalhou):
                chat.responder("?")

    def test_avisa_resultado_cortado(self):
        self.consultar.return_value = (["nome"], [("a",), ("b",)], True)
        with modelo_de_mentira(TABELAS, SQL, "Produtos."):
            self.assertIn("primeiros 2", chat.responder("?"))

    def test_mostra_as_etapas_e_o_sql(self):
        saida = io.StringIO()
        with modelo_de_mentira(TABELAS, SQL, "São 5."), contextlib.redirect_stdout(saida):
            tela = Tela()
            chat.responder("?", tela)
            tela.encerrar()
        for trecho in ("● gerar_sql(", "└ Escrevendo o SQL", "tokens lidos",
                       "1  SELECT count(*)", "2  FROM produtos"):
            self.assertIn(trecho, saida.getvalue())

    def test_encurta_resultado_grande(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            Tela().detalhe("\n".join(str(n) for n in range(20)))
        self.assertIn("(+8 linhas)", saida.getvalue())

    def test_pergunta_sobre_a_estrutura_usa_o_catalogo(self):
        escolha = json.dumps({"tabelas": [banco.CATALOGO]})
        with modelo_de_mentira(escolha):
            self.assertEqual(chat.escolher_tabelas("quantas tabelas?"), [banco.CATALOGO])

    def test_mostra_quando_carrega_o_modelo(self):
        tela = mock.Mock()
        with mock.patch.object(modelo, "esta_carregado", return_value=False):
            with mock.patch.object(modelo, "carregar") as carregar:
                chat.garantir_modelo(tela)
        tela.passo.assert_called_once_with("Carregando o modelo na memória", "carregar()")
        carregar.assert_called_once()

    def test_lembra_so_das_ultimas_mensagens(self):
        historico = []
        self._trocar(modelo, "esta_carregado", return_value=True)
        self._trocar(memoria, "aprender", return_value=[])
        resposta = mock.patch.object(chat, "responder", return_value="resposta")
        with resposta, contextlib.redirect_stdout(io.StringIO()):
            for numero in range(5):
                chat.atender(f"pergunta {numero}", historico)
        self.assertEqual(len(historico), chat.MENSAGENS_LEMBRADAS)
        self.assertEqual(historico[-2]["content"], "pergunta 4")


class TestaMemoria(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for nome, arquivo in (("ARQUIVO_ALMA", "ALMA.md"), ("ARQUIVO_MEMORIA", "MEMORIA.md")):
            troca = mock.patch.object(memoria, nome, Path(pasta.name) / arquivo)
            troca.start()
            self.addCleanup(troca.stop)
        memoria.ARQUIVO_ALMA.write_text(
            "# Alma\n- Sou o Oráculo.\n\n## Aprendido nas conversas\n", encoding="utf-8"
        )

    def test_guarda_sem_repetir_e_esquece_pelo_numero(self):
        memoria.guardar(lembrar=["Gosta de tabelas", "Mora em Natal"])
        self.assertEqual(memoria.guardar(lembrar=["gosta de  tabelas"]), [])
        self.assertEqual(memoria.guardar(esquecer=[1, 99]), ["esqueci: Gosta de tabelas"])
        self.assertEqual(memoria.lembrancas(), ["Mora em Natal"])

    def test_jeito_entra_no_fim_da_alma_sem_apagar_o_resto(self):
        memoria.guardar(jeito=["Responder em tópicos"])
        alma = memoria.ler(memoria.ARQUIVO_ALMA)
        self.assertIn("- Sou o Oráculo.", alma)
        self.assertTrue(alma.endswith("- Responder em tópicos"))

    def test_avisa_quando_a_memoria_enche(self):
        memoria.guardar(lembrar=[f"fato {n}" for n in range(memoria.MAXIMO_DE_ITENS)])
        self.assertIn("memória cheia, esqueci a mais antiga: fato 0",
                      memoria.guardar(lembrar=["fato novo"]))

    def test_alma_e_memoria_vao_para_o_modelo(self):
        memoria.guardar(lembrar=["O nome da pessoa é Ana"])
        with modelo_de_mentira("Oi, Ana!") as perguntar:
            chat.conversar("oi", None)
        instrucoes = perguntar.call_args.args[0]
        self.assertIn("Sou o Oráculo", instrucoes)
        self.assertIn("O nome da pessoa é Ana", instrucoes)

    def test_aprende_com_a_resposta_do_modelo(self):
        escolha = json.dumps({"lembrar": ["Trabalha com leads"], "jeito": [], "esquecer": []})
        with modelo_de_mentira(escolha):
            self.assertEqual(memoria.aprender("trabalho com leads"), ["guardei: Trabalha com leads"])

    def test_memoria_com_erro_nao_derruba_o_chat(self):
        saida = io.StringIO()
        with modelo_de_mentira("isto não é json"), contextlib.redirect_stdout(saida):
            chat.atualizar_memoria("oi")
        self.assertIn("Não consegui atualizar a memória", saida.getvalue())


class TestaJanela(unittest.TestCase):
    def test_barra_mostra_a_situacao_e_o_modelo(self):
        acompanhamento = monitor.Monitor()
        janela = Janela("meu-modelo", acompanhamento, None, None)
        for situacao, esperado in (
            (monitor.INICIANDO, "iniciando"),
            (monitor.PRONTO, "pronto"),
            (monitor.PARADO, "fora da memória"),
            (monitor.SEM_OLLAMA, "Ollama fechado"),
        ):
            acompanhamento.situacao = situacao
            barra = "".join(texto for _, texto in janela.barra())
            self.assertIn(esperado, barra)
            self.assertIn("meu-modelo", barra)

    def test_animacao_redesenha_a_linha_e_emoji_sai(self):
        conversa = Conversa()
        conversa.write("girando 1s\rgirando 2s\nOi \U0001F60A!")
        self.assertEqual(conversa.linhas, ["girando 2s", "Oi !"])

    def test_rola_e_fica_no_lugar_quando_chega_texto(self):
        conversa = Conversa()
        conversa.write("\n".join(str(n) for n in range(30)))

        def primeira():
            conteudo = conversa.create_content(width=20, height=10)
            return "".join(letra for _, letra in conteudo.get_line(0))

        self.assertEqual(primeira(), "20")  # sem rolar, mostra o fim
        conversa.rolar(5)
        self.assertEqual(primeira(), "15")
        conversa.write("\nnovo")
        self.assertEqual(primeira(), "15")
        conversa.rolar(1000)
        self.assertEqual(primeira(), "0")

    def test_quebra_linha_longa_sem_partir_palavra(self):
        conversa = Conversa()
        conversa.write("uma resposta bem comprida")
        conteudo = conversa.create_content(width=12, height=10)
        linhas = ["".join(c for _, c in conteudo.get_line(i)) for i in range(conteudo.line_count)]
        self.assertEqual(linhas, ["uma resposta", "bem comprida"])

    def test_interrompe_so_a_tarefa_pedida(self):
        conversa = Conversa()
        conversa.interromper = threading.current_thread()
        with self.assertRaises(KeyboardInterrupt):
            conversa.write("x")
        conversa.write("y")  # o aviso de interrompido ainda aparece
        self.assertEqual(conversa.linhas, ["y"])


class TestaModelo(unittest.TestCase):
    def test_recebe_a_resposta_aos_pedacos(self):
        linhas = [json.dumps({"message": {"content": c}}) for c in ("São ", "5.", "")]
        ollama = io.BytesIO("\n".join(linhas).encode("utf-8"))
        pedacos = []
        with mock.patch("urllib.request.urlopen", return_value=ollama):
            resposta = modelo.perguntar("instruções", "?", ao_receber=pedacos.append)
        self.assertEqual((pedacos, resposta), (["São ", "5."], "São 5."))

    def test_esquece_o_historico_antigo_quando_nao_cabe(self):
        longo = {"role": "user", "content": "x" * modelo.CONTEXTO * 2}
        curto = {"role": "user", "content": "recente"}
        mensagens = modelo._montar_mensagens("i", "p", [longo, longo, curto, curto])
        self.assertEqual(mensagens[1:-1], [curto, curto])

    def test_recusa_texto_grande_demais(self):
        with self.assertRaisesRegex(modelo.ErroModelo, "grande"):
            modelo.perguntar("x" * (modelo.CONTEXTO * 3), "?")

    def test_avisa_quando_o_ollama_esta_fechado(self):
        with mock.patch.object(modelo, "ENDERECO", "http://localhost:9/api/chat"):
            with self.assertRaisesRegex(modelo.ErroModelo, "Ollama"):
                modelo.perguntar("instruções", "pergunta")


if __name__ == "__main__":
    unittest.main()
