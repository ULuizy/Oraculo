"""Testa o CODIGO com modelo e banco de mentira (respostas fixas).

E rapido, nao precisa do Ollama nem do PostgreSQL.
Para rodar (na pasta do projeto):  .venv\\Scripts\\python -m unittest
"""

import contextlib
import io
import json
import queue
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest import mock

from prompt_toolkit.data_structures import Point
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.mouse_events import MouseButton, MouseEvent, MouseEventType
from prompt_toolkit.output import DummyOutput

from app import config
from app.nucleo import (
    armazem, banco, chat, contas, decisao, empresas, gestao, inteligencias, internet, memoria, modelo, usuarios,
)
from app.nucleo.conectores import TIPOS
from app.terminal import area_de_transferencia, conversa, monitor
from app.terminal.janela import Conversa, Janela
from app.terminal.tela import Tela

TABELAS = json.dumps({"tabelas": ["produtos"]})
SEM_TABELAS = json.dumps({"tabelas": []})
BUSCA = json.dumps({"pesquisa": "cotação do euro"})
SQL = json.dumps({"consultas": ["SELECT count(*) FROM produtos"]})
DUAS = json.dumps({"consultas": ["SELECT 1", "SELECT 2"]})


def modelo_de_mentira(*respostas):
    """Troca o modelo por respostas prontas, entregues na ordem."""
    return mock.patch.object(modelo, "perguntar", side_effect=respostas)


def a_llm_pede(teste, *decisoes):
    """As ferramentas que a LLM pede em cada decisao, na ordem."""
    troca = mock.patch.object(modelo, "escolher_ferramentas", side_effect=list(decisoes))
    teste.addCleanup(troca.stop)
    return troca.start()


class ArmazemDeMentira:
    """A memoria numa lista, com as mesmas funcoes de app/armazem.py."""

    def __init__(self):
        self.itens = []
        self.cargos = []

    def papeis(self):
        return self.cargos

    def conta(self):
        return ("eu@exemplo.com", "Luiz")

    def listar(self, historico=False):
        return [i for i in self.itens if historico or not i.esquecida_em]

    def mudar(self, esquecer=(), novas=()):
        self.itens = [
            i._replace(esquecida_em=datetime.now()) if i.id in esquecer else i
            for i in self.itens
        ]
        for tipo, texto in novas:
            numero = len(self.itens) + 1
            self.itens.append(armazem.Lembranca(numero, tipo, texto, datetime.now(), None))


def usar_empresa_de_mentira(teste, **acesso):
    """Quem fala e da primeira empresa e ve tudo."""
    ficticio = banco.Acesso(TIPOS["postgresql"], **acesso)
    for alvo, nome, valor in (
        (empresas, "atual", lambda: mock.Mock(id=empresas.DA_CASA, nome="Minha empresa")),
        (empresas, "acesso", lambda: ficticio),
        (banco, "acesso_atual", lambda: ficticio),
        (inteligencias, "de_quem_fala", lambda: None),  # a IA local
        (inteligencias, "nome_na_tela", lambda: ""),
    ):
        troca = mock.patch.object(alvo, nome, valor)
        troca.start()
        teste.addCleanup(troca.stop)


def usar_armazem_de_mentira(teste):
    usar_empresa_de_mentira(teste)
    falso = ArmazemDeMentira()
    for nome in ("listar", "mudar", "papeis", "conta"):
        troca = mock.patch.object(armazem, nome, getattr(falso, nome))
        troca.start()
        teste.addCleanup(troca.stop)
    return falso


class TestaFluxo(unittest.TestCase):
    def setUp(self):
        usar_armazem_de_mentira(self)
        self._trocar(internet, "configurada", return_value=False)  # sem busca de verdade
        resultado = (["count"], [(5,)], False)
        self.consultar = self._trocar(banco, "consultar", return_value=resultado)
        self._trocar(banco, "listar_tabelas", return_value=["produtos"])
        self._trocar(banco, "descrever_tabelas", return_value="produtos(id integer)")
        self.pedir = self._trocar(modelo, "escolher_ferramentas", return_value=[decisao.BANCO])

    def _trocar(self, alvo, nome, **opcoes):
        troca = mock.patch.object(alvo, nome, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def test_pergunta_sobre_o_banco(self):
        with modelo_de_mentira(TABELAS, SQL, "São 5."):
            resposta = chat.responder("?")
        self.assertTrue(resposta.startswith("São 5."))
        self.assertIn("SELECT count(*) FROM produtos", resposta)  # fica no historico

    def test_varias_consultas_rodam_uma_de_cada_vez(self):
        with modelo_de_mentira(TABELAS, DUAS, "Pronto.") as perguntar:
            chat.responder("duas coisas")
        self.assertEqual([c.args[0] for c in self.consultar.call_args_list],
                         ["SELECT 1", "SELECT 2"])
        self.assertEqual(perguntar.call_args.args[1].count("Resultado:"), 2)

    def test_avisa_quando_so_parte_das_consultas_funciona(self):
        certo, erro = (["n"], [(1,)], False), banco.ERRO_DE_CONSULTA("x")
        self.consultar.side_effect = [certo, erro, certo, erro]
        with modelo_de_mentira(TABELAS, DUAS, DUAS, "Metade."):
            resposta = chat.responder("?")
        self.assertIn("consulta 2: falhou", resposta)
        self.assertIn("-- falhou: x", resposta)  # o motivo fica no historico

    def test_guarda_a_falha_para_a_proxima_pergunta(self):
        self.consultar.side_effect = banco.ERRO_DE_CONSULTA("coluna x nao existe")
        self._trocar(modelo, "esta_carregado", return_value=True)
        historico = []
        with modelo_de_mentira(TABELAS, SQL, SQL), contextlib.redirect_stdout(io.StringIO()):
            conversa.atender("quantos?", historico)
        self.assertEqual(historico[0]["content"], "quantos?")
        self.assertIn("coluna x nao existe", historico[1]["content"])

    def test_nao_manda_para_o_modelo_mais_linhas_do_que_cabe(self):
        linhas = [("x" * chat.MAXIMO_POR_VALOR,)] * 50
        texto, aviso = chat.resultado_em_texto(chat.Consulta("SELECT", ["n"], linhas), 1000)
        self.assertLess(len(texto), 1200)
        self.assertIn("primeiros 4", aviso)

    def test_conversa_sem_consultar_o_banco(self):
        self.pedir.return_value = []
        with modelo_de_mentira("Olá!") as perguntar:
            self.assertEqual(chat.responder("oi"), "Olá!")
        self.consultar.assert_not_called()
        perguntar.assert_called_once()  # uma decisao e a resposta, mais nada

    def test_banco_que_nao_tem_a_resposta_vira_conversa_com_aviso(self):
        tela = mock.Mock()
        with modelo_de_mentira(SEM_TABELAS, "Não achei."):
            self.assertEqual(chat.responder("?", tela), "Não achei.")
        tela.detalhe.assert_called_with("Respondendo sem consultar o banco", sempre=True)

    def test_decisao_mal_formada_nao_derruba_a_conversa(self):
        self.pedir.side_effect = ValueError("isto não é json")
        with modelo_de_mentira("Olá!"):
            self.assertEqual(chat.responder("oi"), "Olá!")

    def test_ignora_tabela_que_nao_existe(self):
        with modelo_de_mentira(json.dumps({"tabelas": ["inventada"]}), "Não achei."):
            chat.responder("?")
        self.consultar.assert_not_called()

    def test_corrige_sql_com_erro(self):
        self.consultar.side_effect = [banco.ERRO_DE_CONSULTA("x"), (["n"], [(5,)], False)]
        with modelo_de_mentira(TABELAS, SQL, SQL, "São 5."):
            self.assertTrue(chat.responder("?").startswith("São 5."))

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
        with mock.patch.object(config, "MOSTRAR_PASSOS", True), \
                modelo_de_mentira(TABELAS, SQL, "São 5."), contextlib.redirect_stdout(saida):
            tela = Tela()
            chat.responder("?", tela)
            tela.encerrar()
        for trecho in ("● gerar_sql(", "└ Escrevendo o SQL", "tokens lidos",
                       "1  SELECT count(*)", "2  FROM produtos"):
            self.assertIn(trecho, saida.getvalue())

    def test_modo_quieto_esconde_etapas_mas_mostra_o_sql(self):
        saida = io.StringIO()
        with modelo_de_mentira(TABELAS, SQL, "São 5."), contextlib.redirect_stdout(saida):
            tela = Tela()
            chat.responder("?", tela)
            tela.encerrar()
        texto = saida.getvalue()
        self.assertNotIn("gerar_sql(", texto)
        self.assertNotIn("tokens lidos", texto)
        self.assertNotIn("no total", texto)
        self.assertIn("1  SELECT count(*)", texto)

    def test_modo_quieto_avisa_quando_nao_consulta_o_banco(self):
        saida = io.StringIO()
        self.pedir.return_value = []
        with modelo_de_mentira("Oi!"), contextlib.redirect_stdout(saida):
            chat.responder("oi", Tela())
        self.assertIn("Respondendo sem consultar o banco", saida.getvalue())

    def test_modo_quieto_mostra_o_que_mudou_na_memoria(self):
        self._trocar(memoria, "aprender", return_value=["guardei: Mora em Natal"])
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            conversa.atualizar_memoria("moro em Natal")
        self.assertIn("guardei: Mora em Natal", saida.getvalue())

    def perguntar_na_janela(self, pedidas, resposta, guardar=(), interromper=False):
        """Faz uma pergunta inteira e devolve o texto que fica na janela, sem cores."""

        def perguntar(instrucoes, pergunta, formato=None, ao_receber=None, **_):
            if ao_receber:
                for pedaco in resposta.splitlines(keepends=True):
                    ao_receber(pedaco)
                if interromper:
                    raise KeyboardInterrupt
                return resposta
            if "tabelas" in formato["properties"]:
                return TABELAS
            if "consultas" in formato["properties"]:
                return SQL
            return json.dumps({"lembrar": list(guardar), "jeito": [], "esquecer": []})

        self.pedir.return_value = pedidas
        self._trocar(modelo, "esta_carregado", return_value=True)
        saida = Conversa()
        with mock.patch.object(modelo, "perguntar", perguntar):
            with contextlib.redirect_stdout(saida):
                conversa.atender("?", [])
        return re.sub("\033\\[[0-9;]*m", "", "\n".join(saida.linhas))

    def test_resposta_continua_na_tela_depois_da_memoria(self):
        for passos in (False, True):
            for pedidas in ([decisao.BANCO], []):
                with self.subTest(passos=passos, pedidas=pedidas), \
                        mock.patch.object(config, "MOSTRAR_PASSOS", passos):
                    texto = self.perguntar_na_janela(pedidas, "Primeira.\nÚltima.")
                    self.assertIn("♦ Primeira.\n  Última.\n", texto)

    def test_memoria_aparece_abaixo_da_resposta(self):
        texto = self.perguntar_na_janela([], "Anotado.", guardar=["Mora em Natal"])
        self.assertLess(texto.index("Anotado."), texto.index("guardei: Mora em Natal"))

    def test_aviso_de_interrompido_fica_em_outra_linha(self):
        texto = self.perguntar_na_janela([], "Começo", interromper=True)
        self.assertIn("Começo\n(interrompido)", texto)

    def test_encurta_resultado_grande(self):
        saida = io.StringIO()
        with mock.patch.object(config, "MOSTRAR_PASSOS", True), \
                contextlib.redirect_stdout(saida):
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

    def test_guarda_a_conversa_inteira(self):
        historico = []
        self._trocar(modelo, "esta_carregado", return_value=True)
        self._trocar(memoria, "aprender", return_value=[])
        resposta = mock.patch.object(chat, "responder", return_value="resposta")
        with resposta, contextlib.redirect_stdout(io.StringIO()):
            for numero in range(20):
                conversa.atender(f"pergunta {numero}", historico)
        self.assertEqual(len(historico), 40)
        self.assertEqual(historico[0]["content"], "pergunta 0")

    def test_avisa_quando_o_comeco_da_conversa_nao_cabe(self):
        antiga = {"role": "user", "content": "x" * modelo.CONTEXTO * 3}

        def conversar(pergunta, escrever, historico=()):
            modelo._montar_mensagens("i", pergunta, list(historico))
            return "Oi."

        self.pedir.return_value = []
        self._trocar(chat, "conversar", new=conversar)
        tela = mock.Mock()
        chat.responder("oi", tela, (antiga, antiga))
        tela.escrever.assert_called_once_with(f"\n{chat.CONVERSA_GRANDE}")


class TestaContas(unittest.TestCase):
    """As regras do /usuario. O banco de verdade e testado em test_seguranca."""

    def setUp(self):
        self.armazem = usar_armazem_de_mentira(self)
        self._trocar(armazem, "dono", return_value="eu@exemplo.com")
        self._trocar(armazem, "esquecer_contas_do_windows")
        self.nome = self._trocar(usuarios, "mudar_apelido", side_effect=lambda conta, novo: novo)
        self.email = self._trocar(usuarios, "mudar_email", side_effect=lambda conta, novo: novo)
        self.senha = self._trocar(gestao, "gerar_senha", return_value="senha-provisoria")
        self.da_empresa = self._trocar(empresas, "e_subconta", return_value=True)

    def _trocar(self, alvo, nome, **opcoes):
        troca = mock.patch.object(alvo, nome, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def nada_mudou(self):
        for funcao in (self.nome, self.email, self.senha):
            funcao.assert_not_called()

    def test_so_reconhece_o_comando_inteiro(self):
        self.assertTrue(contas.eh_comando("/usuario eu nome Ana"))
        self.assertTrue(contas.eh_comando("/usuario"))
        for texto in ("/usuarios eu nome Ana", "usuario eu", "me chame de /usuario", ""):
            self.assertFalse(contas.eh_comando(texto), texto)

    def test_cada_pessoa_muda_a_propria_conta(self):
        self.assertIn("Aninha", contas.tratar("/usuario eu nome Aninha").mostrar)
        self.nome.assert_called_with("eu@exemplo.com", "Aninha")
        for conta in ("eu", "EU@exemplo.com"):
            contas.tratar(f"/usuario {conta} email novo@exemplo.com")
            self.email.assert_called_with("eu@exemplo.com", "novo@exemplo.com")

    def test_quem_nao_e_empresa_nao_mexe_na_conta_de_outro(self):
        for campo in ("nome Bia", "email bia2@exemplo.com", "senha"):
            with self.subTest(campo=campo):
                resposta = contas.tratar(f"/usuario bia@exemplo.com {campo}")
                self.assertEqual(resposta.mostrar, contas.SO_A_EMPRESA)
        self.armazem.cargos, self.da_empresa.return_value = ["empresa"], False  # funcionario de outra empresa
        self.assertEqual(contas.tratar("/usuario bia@exemplo.com senha").mostrar, contas.SO_A_EMPRESA)
        self.nada_mudou()

    def test_a_empresa_muda_a_conta_de_um_funcionario(self):
        self.armazem.cargos = ["empresa"]
        contas.tratar("/usuario Bia@exemplo.com nome Bia Souza")
        self.nome.assert_called_with("bia@exemplo.com", "Bia Souza")
        contas.tratar("/usuario bia@exemplo.com email bia2@exemplo.com")
        self.email.assert_called_with("bia@exemplo.com", "bia2@exemplo.com")

    def test_senha_de_outro_aparece_uma_vez_e_nao_vai_para_o_historico(self):
        self.armazem.cargos = ["empresa"]
        resposta = contas.tratar("/usuario bia@exemplo.com senha")
        self.senha.assert_called_once_with("bia@exemplo.com")
        self.assertIn("senha-provisoria", resposta.mostrar)
        self.assertNotIn("senha-provisoria", resposta.guardar)

    def test_ninguem_redefine_a_propria_senha_pelo_comando(self):
        self.armazem.cargos = ["empresa"]
        for conta in ("eu", "eu@exemplo.com"):
            self.assertEqual(contas.tratar(f"/usuario {conta} senha").mostrar, contas.SENHA_PROPRIA)
        self.senha.assert_not_called()

    def test_pela_web_a_empresa_tambem_pode(self):
        self.armazem.cargos = ["empresa"]
        with armazem.como("eu@exemplo.com"):
            contas.tratar("/usuario bia@exemplo.com nome Bia")
        self.nome.assert_called_once()

    def test_pedido_incompleto_mostra_a_ajuda(self):
        for texto in ("/usuario", "/usuario eu", "/usuario eu nome", "/usuario eu email",
                      "/usuario eu apagar"):
            with self.subTest(texto=texto):
                self.assertEqual(contas.tratar(texto).mostrar, contas.AJUDA)
        self.nada_mudou()

    def test_recusa_do_banco_vira_mensagem(self):
        self.nome.side_effect = usuarios.ContaRecusada("O nome deve ter de 1 a 40 caracteres.")
        self.assertIn("1 a 40", contas.tratar("/usuario eu nome x").mostrar)
        self.email.side_effect = banco.ErroBanco("Ligue o PostgreSQL.")
        self.assertIn("Ligue", contas.tratar("/usuario eu email a@b.com").mostrar)

    def test_no_terminal_nao_chama_o_modelo_e_guarda_so_o_que_vale(self):
        self.armazem.cargos = ["empresa"]
        self._trocar(chat, "garantir_modelo", side_effect=AssertionError("nao era para usar"))
        historico = []
        with contextlib.redirect_stdout(io.StringIO()) as tela:
            conversa.atender("/usuario bia@exemplo.com senha", historico)
        self.assertIn("senha-provisoria", tela.getvalue())
        self.assertNotIn("senha-provisoria", str(historico))
        self.assertEqual(len(historico), 2)


class TestaInternet(unittest.TestCase):
    PAGINA = {"title": "Dólar hoje", "url": "https://exemplo.com/dolar", "content": "R$ 5"}

    def setUp(self):
        usar_armazem_de_mentira(self)
        self.env = self._trocar(config, "ler_env", return_value={"TAVILY_API_KEY": "tvly-x"})

    def _trocar(self, alvo, nome, **opcoes):
        troca = mock.patch.object(alvo, nome, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    COTACAO = {"bid": "5.6788", "create_date": "2026-12-21 14:16:21"}

    def _busca(self, paginas):
        def responder(pedido, timeout):
            cotacao = isinstance(pedido, str)  # a cotacao e um endereco simples
            dados = {"USDBRL": self.COTACAO, "EURBRL": self.COTACAO} if cotacao else {
                "results": paginas}
            return io.BytesIO(json.dumps(dados).encode("utf-8"))

        return self._trocar(urllib.request, "urlopen", side_effect=responder)

    def test_so_o_texto_digitado_sai_do_computador(self):
        rede = self._busca([self.PAGINA])
        perguntar = self._trocar(modelo, "perguntar", return_value="Está R$ 5.")
        consultar = self._trocar(banco, "consultar")
        historico = ({"role": "assistant", "content": "faturamento secreto"},)
        resposta = chat.responder("/web cotação do dólar", historico=historico)

        pedido = rede.call_args.args[0]
        self.assertEqual(json.loads(pedido.data)["query"], "cotação do dólar")
        self.assertNotIn("secreto", pedido.data.decode("utf-8"))
        self.assertEqual(pedido.get_header("Authorization"), "Bearer tvly-x")
        self.assertIn("R$ 5", perguntar.call_args.args[1])
        self.assertIn("https://exemplo.com/dolar", resposta)
        consultar.assert_not_called()

    def test_sem_chave_explica_o_que_fazer(self):
        self.env.return_value = {}
        with self.assertRaisesRegex(internet.ErroInternet, "TAVILY_API_KEY"):
            chat.responder("/web algo")

    def test_cota_esgotada(self):
        erro = urllib.error.HTTPError(internet.ENDERECO, 432, "", None, io.BytesIO())
        self.addCleanup(erro.close)
        self._trocar(urllib.request, "urlopen", side_effect=erro)
        with self.assertRaisesRegex(internet.ErroInternet, "cota"):
            internet.pesquisar("algo")

    def test_o_modelo_recebe_a_hora_do_computador(self):
        relogio = self._trocar(chat, "datetime")
        relogio.now.return_value = datetime(2026, 12, 21, 14, 15)
        perguntar = self._trocar(modelo, "perguntar", return_value="São 14:15.")
        chat.conversar("que horas são?", None)
        self.assertIn("14:15 de segunda-feira, 21/12/2026", perguntar.call_args.args[0])

    def _perguntas_ao_modelo(self, *respostas):
        self._trocar(banco, "listar_tabelas", return_value=["produtos"])
        return self._trocar(modelo, "perguntar", side_effect=list(respostas))

    def test_pesquisa_sozinho_sem_contar_o_que_o_oraculo_respondeu(self):
        rede = self._busca([self.PAGINA])
        a_llm_pede(self, [decisao.INTERNET], [])
        perguntar = self._perguntas_ao_modelo(BUSCA, "Está R$ 6.")
        historico = ({"role": "user", "content": "e o dólar?"},
                     {"role": "assistant", "content": "telefone secreto do cliente"})
        resposta = chat.responder("e o euro?", historico=historico)

        montagem = perguntar.call_args_list[0]
        self.assertIn("e o dólar?", montagem.args[0])
        self.assertNotIn("secreto", montagem.args[0] + str(montagem.kwargs))
        self.assertEqual(json.loads(rede.call_args.args[0].data)["query"], "cotação do euro")
        self.assertIn("e o euro?", perguntar.call_args.args[1])
        self.assertIn("https://exemplo.com/dolar", resposta)

    def test_conversa_comum_nao_vai_para_a_internet(self):
        rede = self._busca([])
        a_llm_pede(self, [])
        self._perguntas_ao_modelo("Tudo bem!")
        self.assertEqual(chat.responder("oi"), "Tudo bem!")
        rede.assert_not_called()

    def test_busca_que_falha_nao_derruba_a_conversa(self):
        self._trocar(urllib.request, "urlopen", side_effect=OSError("sem rede"))
        a_llm_pede(self, [decisao.INTERNET], [])
        self._perguntas_ao_modelo(BUSCA, "Sem internet.")
        self.assertEqual(chat.responder("notícias?"), "Sem internet.")

    def _banco_com_segredo(self):
        self._trocar(banco, "listar_tabelas", return_value=["produtos"])
        self._trocar(banco, "descrever_tabelas", return_value="produtos(id integer)")
        self._trocar(banco, "consultar", return_value=(["total"], [("valor-secreto",)], False))

    def test_usa_banco_e_internet_na_mesma_pergunta_sem_vazar_o_banco(self):
        for decisoes in ([[decisao.BANCO, decisao.INTERNET]],
                         [[decisao.BANCO], [decisao.INTERNET]],
                         [[decisao.INTERNET], [decisao.BANCO]]):
            with self.subTest(decisoes=decisoes):
                rede = self._busca([self.PAGINA])
                self._banco_com_segredo()
                a_llm_pede(self, *decisoes)  # com as duas usadas, nao ha outra decisao
                respostas = {"tabelas": TABELAS, "consultas": SQL, "pesquisa": BUSCA}
                pedidos = []

                def perguntar(instrucoes, pergunta, formato=None, **_):
                    campo = next(iter(formato["properties"])) if formato else "resposta"
                    pedidos.append((campo, instrucoes + pergunta))
                    return respostas.get(campo, "Deu R$ 6.")

                self._trocar(modelo, "perguntar", new=perguntar)
                resposta = chat.responder("faturamento em euro?")

                textos = dict(pedidos)
                self.assertNotIn("valor-secreto", textos["pesquisa"])
                self.assertNotIn("valor-secreto", str([c.args[0] if isinstance(c.args[0], str)
                                                       else c.args[0].data
                                                       for c in rede.call_args_list]))
                self.assertIn("valor-secreto", textos["resposta"])
                self.assertIn("R$ 5", textos["resposta"])
                self.assertIn("https://exemplo.com/dolar", resposta)
                self.assertIn("SELECT count(*)", resposta)

    def test_decide_de_novo_vendo_o_que_o_banco_trouxe(self):
        self._banco_com_segredo()
        pedir = a_llm_pede(self, [decisao.BANCO], [])
        self._perguntas_ao_modelo(TABELAS, SQL, "Pronto.")
        chat.responder("quanto?")
        self.assertEqual(list(pedir.call_args_list[0].args[2]), [decisao.BANCO, decisao.INTERNET])
        self.assertEqual(list(pedir.call_args_list[1].args[2]), [decisao.INTERNET])
        self.assertIn("valor-secreto", pedir.call_args_list[1].args[1])

    def test_sem_nada_publico_para_buscar_nao_pesquisa(self):
        rede = self._busca([self.PAGINA])
        a_llm_pede(self, [decisao.INTERNET], [])
        self._perguntas_ao_modelo(json.dumps({"pesquisa": ""}), "Não sei.")
        self.assertEqual(chat.responder("telefone do cliente João?"), "Não sei.")
        rede.assert_not_called()

    def test_moeda_vem_com_a_cotacao_ao_vivo(self):
        rede = self._busca([self.PAGINA])
        primeira = internet.pesquisar("cotação do dólar hoje")[0]
        self.assertEqual(primeira["trecho"], "Dólar comercial: R$ 5,68 em 21/12/2026 às 14:16.")
        self.assertTrue(rede.call_args_list[0].args[0].endswith("/USD-BRL"))
        self.assertEqual(internet.cotacao_ao_vivo("horário do comércio"), [])

    def test_avisa_quando_a_cotacao_nao_responde(self):
        self._trocar(urllib.request, "urlopen", side_effect=OSError("fora do ar"))
        self.assertIn("não respondeu", internet.cotacao_ao_vivo("euro")[0]["trecho"])

    def test_web_sozinho_nao_pesquisa(self):
        rede = self._busca([])
        self.assertEqual(chat.responder("/web"), chat.COMO_PESQUISAR)
        rede.assert_not_called()


class TestaMemoria(unittest.TestCase):
    def setUp(self):
        usar_armazem_de_mentira(self)
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for nome, arquivo in (("ARQUIVO_ALMA", "ALMA.md"), ("ARQUIVO_MEMORIA", "MEMORIA.md")):
            troca = mock.patch.object(memoria, nome, Path(pasta.name) / arquivo)
            troca.start()
            self.addCleanup(troca.stop)
        memoria.ARQUIVO_ALMA.write_text("# Alma\n- Sou o Oráculo.\n", encoding="utf-8")

    def _sem_banco_da_empresa(self):
        troca = mock.patch.object(banco, "listar_tabelas", return_value=["produtos"])
        self.addCleanup(troca.stop)
        troca.start()

    def ativas(self):
        return [item.texto for item in armazem.listar()]

    def test_guarda_sem_repetir_e_esquece_sem_apagar(self):
        memoria.guardar(lembrar=["Gosta de tabelas", "Mora em Natal"])
        self.assertEqual(memoria.guardar(lembrar=["gosta de  tabelas"]), [])
        self.assertEqual(memoria.guardar(esquecer=[1, 99]), ["esqueci: Gosta de tabelas"])
        self.assertEqual(self.ativas(), ["Mora em Natal"])
        historico = memoria.relatorio().split("Esquecido")[1]
        self.assertIn("Gosta de tabelas", historico)

    def test_jeito_vai_para_o_modelo_sem_mudar_a_alma(self):
        alma = memoria.ler(memoria.ARQUIVO_ALMA)
        memoria.guardar(jeito=["Responder em tópicos"])
        self.assertEqual(memoria.ler(memoria.ARQUIVO_ALMA), alma)
        self.assertIn("aja:\n- Responder em tópicos", memoria.contexto())

    def test_a_tela_troca_a_alma_e_as_anotacoes_guardando_a_versao_antiga(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        alma, anotacoes = Path(pasta.name, "ALMA.md"), Path(pasta.name, "MEMORIA.md")
        alma.write_text("Alma antiga.\n", encoding="utf-8")
        for nome, valor in (("ARQUIVO_ALMA", alma), ("ARQUIVO_MEMORIA", anotacoes),
                            ("PASTA_DAS_VERSOES", Path(pasta.name, "antigas"))):
            troca = mock.patch.object(memoria, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        memoria.mudar_texto("alma", "  Alma nova.  ")
        memoria.mudar_texto("anotacoes", "- Ao contar leads, ignorar os apagados")
        self.assertEqual(memoria.retrato()["alma"], "Alma nova.")
        self.assertIn("Alma nova.", memoria.contexto())
        self.assertEqual(memoria.anotacoes(), ["Ao contar leads, ignorar os apagados"])
        (antiga,) = Path(pasta.name, "antigas").glob("ALMA_*.md")  # a versao antiga ficou
        self.assertEqual(antiga.read_text(encoding="utf-8"), "Alma antiga.\n")
        memoria.mudar_texto("alma", "Alma nova.")  # igual: nao gera outra copia
        self.assertEqual(len(list(Path(pasta.name, "antigas").glob("ALMA_*.md"))), 1)
        for nome, texto in (("alma", "  "), ("alma", "x" * (memoria.MAXIMO_DO_TEXTO + 1)), ("outro", "x")):
            with self.subTest(nome=nome), self.assertRaises(ValueError):
                memoria.mudar_texto(nome, texto)
        self.assertEqual(memoria.ler(alma), "Alma nova.")

    def test_a_tela_inclui_troca_e_esquece_sem_apagar(self):
        memoria.mudar_item("incluir", tipo="fato", texto="  Mora   em Natal ")
        memoria.mudar_item("incluir", tipo="jeito", texto="Responder em tópicos")
        retrato = memoria.retrato()
        self.assertEqual([i["texto"] for i in retrato["fatos"]], ["Mora em Natal"])
        self.assertEqual([i["texto"] for i in retrato["jeitos"]], ["Responder em tópicos"])
        fato, jeito = retrato["fatos"][0]["id"], retrato["jeitos"][0]["id"]
        memoria.mudar_item("trocar", fato, texto="Mora em Recife")  # o tipo continua o mesmo
        memoria.mudar_item("esquecer", jeito)
        retrato = memoria.retrato()
        self.assertEqual([i["texto"] for i in retrato["fatos"]], ["Mora em Recife"])
        self.assertEqual(retrato["jeitos"], [])
        historico = [i.texto for i in armazem.listar(historico=True)]
        self.assertEqual(sorted(historico), ["Mora em Natal", "Mora em Recife", "Responder em tópicos"])

    def test_a_tela_recusa_o_que_nao_faz_sentido(self):
        memoria.mudar_item("incluir", tipo="fato", texto="Gosta de café")
        for argumentos in (("incluir", None, "fato", "  "), ("incluir", None, "outro", "x"),
                           ("trocar", 99, "fato", "x"), ("esquecer", 99, "fato", ""),
                           ("apagar", 1, "fato", "x"), ("trocar", 1, "fato", "")):
            with self.subTest(argumentos=argumentos), self.assertRaises(ValueError):
                memoria.mudar_item(*argumentos)
        self.assertEqual(memoria.mudar_item("incluir", tipo="fato", texto="gosta de café"),
                         ["isso já estava guardado"])

    def test_o_modelo_sabe_mandar_a_pessoa_para_o_comando_e_nao_guarda_a_conta(self):
        self.assertIn("/usuario", memoria.contexto())
        self.assertIn(f"{modelo.MODELO} (local)", memoria.contexto())
        self.assertIn("suporte", memoria.contexto())  # a regra de nao mandar a pessoa ao suporte
        with modelo_de_mentira(json.dumps({"lembrar": [], "jeito": [], "esquecer": []})) as perguntar:
            memoria.aprender("mude meu email para novo@exemplo.com")
        self.assertIn("nunca os guarde como fato", perguntar.call_args.args[0])

    def test_o_modelo_sabe_quem_fala_para_nao_procurar_a_pessoa_no_banco(self):
        esperado = "e-mail eu@exemplo.com, nome de exibição Luiz"
        self.assertIn(esperado, memoria.contexto())
        self._sem_banco_da_empresa()
        with modelo_de_mentira(SEM_TABELAS) as perguntar:
            chat.escolher_tabelas("qual é o meu e-mail?")
        self.assertIn(esperado, perguntar.call_args.args[0])
        self.assertNotIn("tópicos", memoria.lembrancas_em_texto())

    def test_junta_anotacoes_a_mao_sem_mexer_no_arquivo(self):
        texto = "## Regras\n\n- Lead apagado não conta\n\n<!-- exemplo -->\n"
        memoria.ARQUIVO_MEMORIA.write_text(texto, encoding="utf-8")
        memoria.guardar(lembrar=["Mora em Natal"])
        self.assertEqual(memoria.lembrancas_em_texto(),
                         "- Lead apagado não conta\n- Mora em Natal")
        self.assertEqual(memoria.ARQUIVO_MEMORIA.read_text(encoding="utf-8"), texto)

    def test_avisa_quando_a_memoria_enche(self):
        memoria.guardar(lembrar=[f"fato {n}" for n in range(memoria.MAXIMO_DE_ITENS)])
        self.assertIn("memória cheia, esqueci a mais antiga: fato 0",
                      memoria.guardar(lembrar=["fato novo"]))
        self.assertEqual(len(self.ativas()), memoria.MAXIMO_DE_ITENS)

    def test_alma_e_memoria_vao_para_o_modelo(self):
        memoria.guardar(lembrar=["O nome da pessoa é Ana"])
        with modelo_de_mentira("Oi, Ana!") as perguntar:
            chat.conversar("oi", None)
        instrucoes = perguntar.call_args.args[0]
        self.assertIn("Sou o Oráculo", instrucoes)
        self.assertIn("O nome da pessoa é Ana", instrucoes)

    def test_se_apresenta_so_para_quem_ainda_nao_conhece(self):
        historico, saida = [], io.StringIO()
        with contextlib.redirect_stdout(saida):
            conversa.cumprimentar(historico)
            memoria.guardar(lembrar=["O nome da pessoa é Ana"])
            conversa.cumprimentar(historico)
        self.assertEqual(saida.getvalue().count("eu sou o Oráculo"), 1)
        self.assertEqual(historico, [{"role": "assistant", "content": conversa.SAUDACAO}])

    def test_so_o_bate_papo_usa_temperatura(self):
        with modelo_de_mentira("Oi!") as perguntar:
            chat.conversar("oi", None)
        self.assertEqual(perguntar.call_args.kwargs["temperatura"], chat.TEMPERATURA_DA_CONVERSA)
        self._sem_banco_da_empresa()
        with modelo_de_mentira(SEM_TABELAS) as perguntar:
            chat.escolher_tabelas("oi")
        self.assertNotIn("temperatura", perguntar.call_args.kwargs)

    def test_aprende_com_a_resposta_do_modelo(self):
        escolha = json.dumps({"lembrar": ["Trabalha com leads"], "jeito": [], "esquecer": []})
        with modelo_de_mentira(escolha):
            self.assertEqual(memoria.aprender("trabalho com leads"), ["guardei: Trabalha com leads"])

    def test_memoria_com_erro_nao_derruba_o_chat(self):
        saida = io.StringIO()
        with modelo_de_mentira("isto não é json"), contextlib.redirect_stdout(saida):
            conversa.atualizar_memoria("oi")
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

    def arrastar(self, conversa, de, ate):
        for tipo, (coluna, linha) in ((MouseEventType.MOUSE_DOWN, de),
                                      (MouseEventType.MOUSE_MOVE, ate)):
            conversa.mouse_handler(MouseEvent(
                Point(x=coluna, y=linha), tipo, MouseButton.LEFT, frozenset()))

    def test_copia_o_trecho_marcado_sem_as_quebras_da_janela(self):
        conversa = Conversa()
        conversa.write("uma resposta bem comprida\n\033[97moutra linha\033[0m")
        conversa.create_content(width=12, height=10)
        self.arrastar(conversa, (4, 0), (2, 1))  # duas linhas na tela, uma no texto
        self.assertEqual(conversa.selecionado(), "resposta bem")
        self.arrastar(conversa, (4, 2), (4, 1))  # de baixo para cima
        self.assertEqual(conversa.selecionado(), "comprida\noutra")
        conteudo = conversa.create_content(width=12, height=10)
        self.assertIn("reverse", conteudo.get_line(2)[0][0])
        self.arrastar(conversa, (0, 0), (0, 0))  # so um clique
        self.assertEqual(conversa.selecionado(), "")

    def teclar(self, teclas, copiado=""):
        """Digita na janela de verdade; devolve (o que saiu, o que foi copiado)."""
        area = {"texto": copiado}
        enviadas = []
        with mock.patch.object(area_de_transferencia, "ler", lambda: area["texto"]), \
                mock.patch.object(area_de_transferencia, "copiar",
                                  lambda texto: area.update(texto=texto)), \
                create_pipe_input() as entrada, contextlib.redirect_stdout(io.StringIO()):
            janela = Janela("m", monitor.Monitor(), None, None)
            janela.executar = lambda funcao, pergunta: enviadas.append(pergunta)
            app = janela.montar(entrada, DummyOutput())
            entrada.send_text(teclas + "\r\x04")  # Enter envia; Ctrl+D sai
            app.run()
        return enviadas, area["texto"]

    def test_control_v_cola_na_caixa(self):
        enviadas, _ = self.teclar("ver: \x16", copiado="linha 1\r\nlinha 2")
        self.assertEqual(enviadas, ["ver: linha 1\nlinha 2"])

    def test_control_c_copia_o_marcado_e_nao_fecha_o_chat(self):
        shift_esquerda = "\x1b[1;2D"
        enviadas, copiado = self.teclar("oi mundo" + shift_esquerda * 5 + "\x03")
        self.assertEqual(copiado, "mundo")
        self.assertEqual(enviadas, ["oi mundo"])
        self.assertEqual(self.teclar("a\x03b")[0], ["ab"])  # sem nada marcado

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

    def _escolher(self, mensagens, ferramentas=True):
        """Devolve (o que foi pedido, o pedido enviado ao Ollama, linhas que sobraram)."""
        ollama = io.BytesIO("\n".join(json.dumps({"message": m}) for m in mensagens).encode())
        with mock.patch.object(modelo, "_aceita_ferramentas", return_value=ferramentas), \
                mock.patch("urllib.request.urlopen", return_value=ollama) as rede:
            ollama.close = lambda: None  # para conferir o que ficou sem ler
            pedidas = modelo.escolher_ferramentas("i", "?", decisao.FERRAMENTAS)
        return pedidas, json.loads(rede.call_args.args[0].data), ollama.read()

    def test_o_modelo_pede_ferramentas(self):
        chamadas = [{"function": {"name": nome, "arguments": {}}} for nome in decisao.FERRAMENTAS]
        pedidas, pedido, _ = self._escolher([
            {"content": "Vou olhar."}, {"content": "", "tool_calls": chamadas[:1]},
            {"content": "", "tool_calls": chamadas[1:]}])
        self.assertEqual(pedidas, [decisao.BANCO, decisao.INTERNET])
        self.assertEqual([f["function"]["name"] for f in pedido["tools"]], pedidas)

    def test_para_cedo_quando_o_modelo_comeca_a_responder(self):
        pedidas, _, sobra = self._escolher([{"content": "palavra " * 5}] * 50)
        self.assertEqual(pedidas, [])
        self.assertTrue(sobra)

    def test_modelo_sem_ferramentas_escolhe_por_json(self):
        escolha = json.dumps({"ferramentas": [decisao.INTERNET]})
        pedidas, pedido, _ = self._escolher([{"content": escolha}], ferramentas=False)
        self.assertEqual(pedidas, [decisao.INTERNET])
        self.assertNotIn("tools", pedido)
        self.assertIn(decisao.FERRAMENTAS[decisao.BANCO], pedido["messages"][0]["content"])

    def test_a_ficha_diz_se_o_modelo_aceita_ferramentas(self):
        for capacidades, esperado in ((["completion", "tools"], True), (["completion"], False)):
            ficha = io.BytesIO(json.dumps({"capabilities": capacidades}).encode())
            with mock.patch("urllib.request.urlopen", return_value=ficha):
                self.assertEqual(modelo._aceita_ferramentas(str(capacidades)), esperado)

    def test_ignora_ferramenta_inventada_ou_repetida(self):
        usar_armazem_de_mentira(self)
        a_llm_pede(self, ["apagar_tudo", decisao.BANCO, decisao.BANCO])
        self.assertEqual(decisao.decidir("?", [decisao.BANCO]), [decisao.BANCO])

    def test_esquece_o_historico_antigo_quando_nao_cabe(self):
        longo = {"role": "user", "content": "x" * modelo.CONTEXTO * 2}
        curto = {"role": "user", "content": "recente"}
        mensagens = modelo._montar_mensagens("i", "p", [longo, longo, curto, curto])
        self.assertEqual(mensagens[1:-1], [curto, curto])

    def test_recusa_texto_grande_demais(self):
        with self.assertRaisesRegex(modelo.ErroModelo, "grande"):
            modelo.perguntar("x" * (modelo.CONTEXTO * 3), "?")

    def test_avisa_quando_o_ollama_esta_fechado(self):
        with mock.patch.object(modelo, "ENDERECO", "http://127.0.0.1:9/api/chat"):
            with self.assertRaisesRegex(modelo.ErroModelo, "Ollama"):
                modelo.perguntar("instruções", "pergunta")


if __name__ == "__main__":
    unittest.main()
