"""A administracao (/admin) inteira, por HTTP, num PostgreSQL temporario: login a parte, listas e mudancas."""

import contextlib
import io
import json
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import psycopg
import uvicorn

from app.api import aplicacao, sessoes, sessoes_do_administrador
from app.api.rotas import administracao as rotas_da_administracao
from app.nucleo import administradores, armazem, gestao, memoria, secoes, usuarios
from scripts import preparar_banco, preparar_memoria
from scripts import usuarios as cadastro
from testes import postgres_temporario
from testes.navegador import corpo_selado

ORACULO = "oraculo_teste_admin"
CHEFE, ANA, BETO, ZECA = "chefe@oraculo.com", "ana@a.com", "beto@a.com", "zeca@b.com"
SENHA = "uma senha bem longa"


class TestaAdministracao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        postgres_temporario.usar(cls)
        troca = mock.patch.object(armazem, "NOME_BANCO", ORACULO)
        troca.start()
        cls.addClassCleanup(troca.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            preparar_memoria.main(ORACULO)
        cls.addClassCleanup(armazem.fechar_conexoes)
        cls.hash = usuarios.hash_da_senha(SENHA)

    def setUp(self):
        for tabela in ("inteligencias", "conexoes", "filtros_da_pessoa", "papeis", "lembrancas", "convites", "usuarios", "administradores", "empresas"):
            cadastro._executar(f"DELETE FROM {tabela}")
        cadastro._executar("INSERT INTO administradores (email, senha_hash) VALUES (%s, %s)", (CHEFE, self.hash))
        self.a, self.b = (cadastro.empresa_da_conta(nome) for nome in ("Padaria 100%", "Oficina_B"))
        for email, empresa, dona in ((ANA, self.a, True), (BETO, self.a, False), (ZECA, self.b, True)):
            cadastro._executar("SELECT criar_conta(%s, %s, %s, %s)", (email, self.hash, empresa, dona))
        with armazem.como(BETO):
            armazem.mudar(novas=[("fato", "Gosta de café"), ("jeito", "Respostas curtas")])
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for nome in ("ARQUIVO_ALMA", "ARQUIVO_ALMA_PADRAO", "ARQUIVO_MEMORIA", "PASTA_DAS_VERSOES"):
            self._trocar(memoria, nome, Path(pasta.name, nome.lower()))
        memoria.ARQUIVO_ALMA_PADRAO.write_text("alma modelo", encoding="utf-8")
        for alvo, nome, valor in ((sessoes, "SESSOES", {}), (sessoes, "SENHAS_ERRADAS", {}), (sessoes, "ESPERA_APOS_SENHA_ERRADA", 0),
                                  (sessoes_do_administrador, "ABERTAS", {})):
            self._trocar(alvo, nome, valor)
        servidor = uvicorn.Server(uvicorn.Config(aplicacao.criar(), port=0, log_level="error"))
        linha = threading.Thread(target=servidor.run, daemon=True)
        linha.start()
        self.addCleanup(linha.join)
        self.addCleanup(setattr, servidor, "should_exit", True)
        while not servidor.started:
            time.sleep(0.01)
        self.endereco = f"http://127.0.0.1:{servidor.servers[0].sockets[0].getsockname()[1]}/api"
        self.chefe = self.entrar(CHEFE, "/admin")

    def _trocar(self, alvo, nome, valor):
        troca = mock.patch.object(alvo, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)

    def pedir(self, caminho, corpo=None, cookie=""):
        pedido = urllib.request.Request(self.endereco + caminho, data=None if corpo is None else json.dumps(corpo_selado(corpo)).encode(),
                                        headers={"Content-Type": "application/json", "Cookie": cookie})
        try:
            with urllib.request.urlopen(pedido, timeout=10) as resposta:
                return resposta.status, json.loads(resposta.read()), resposta.headers
        except urllib.error.HTTPError as erro:
            with erro:
                return erro.code, json.loads(erro.read()), erro.headers

    def entrar(self, email, onde="", senha=SENHA):
        status, dados, cabecalhos = self.pedir(f"{onde}/entrar", {"nome": email, "senha": senha})
        self.assertEqual(status, 200, dados)
        self.cookie_inteiro = cabecalhos["Set-Cookie"]
        return self.cookie_inteiro.split(";")[0]

    def admin(self, caminho, corpo=None, espera=200):
        status, dados, _ = self.pedir(f"/admin{caminho}", corpo, self.chefe)
        self.assertEqual(status, espera, dados)
        return dados

    def lista(self, secao, espera=200, **endereco):
        return self.admin(f"/{secao}?{urllib.parse.urlencode(endereco)}", espera=espera)

    def ficha(self, secao, registro, espera=200):
        return self.admin(f"/{secao}/{urllib.parse.quote(str(registro), safe='')}", espera=espera)

    @contextlib.contextmanager
    def consultas(self):
        """O que foi pedido ao banco do Oraculo, sem a conferencia de cada conexao."""
        feitas, de_verdade = [], psycopg.Connection.execute

        def anotar(conexao, consulta, *resto, **outros):
            if consulta != "SELECT 1":
                feitas.append(consulta)
            return de_verdade(conexao, consulta, *resto, **outros)

        with mock.patch.object(psycopg.Connection, "execute", anotar):
            yield feitas

    def ids(self, secao, **outros):
        return [linha["id"] for linha in self.lista(secao, **outros)["linhas"]]

    # ---------- o login

    def test_cada_login_so_entra_na_sua_porta(self):
        inexistente = self.pedir("/entrar", {"nome": "ninguem@x.com", "senha": SENHA})[:2]
        self.assertEqual(self.pedir("/entrar", {"nome": CHEFE, "senha": SENHA})[:2], inexistente)  # nem diz que existe
        self.assertEqual(inexistente[0], 401)
        self.assertEqual(self.pedir("/admin/entrar", {"nome": ANA, "senha": SENHA})[0], 401)
        self.assertEqual(self.pedir("/admin/eu", cookie=self.chefe)[1]["email"], CHEFE)
        ana = self.entrar(ANA)
        for cookie, onde in ((ana, "/admin/eu"), (self.chefe, "/eu"), ("", "/admin/eu")):
            self.assertIsNone(self.pedir(onde, cookie=cookie)[1])
        # nem com o valor de um cookie posto no nome do outro
        self.assertIsNone(self.pedir("/admin/eu", cookie=ana.replace(sessoes.COOKIE, sessoes_do_administrador.COOKIE))[1])
        self.assertIsNone(self.pedir("/eu", cookie=self.chefe.replace(sessoes_do_administrador.COOKIE, sessoes.COOKIE))[1])
        self.assertEqual(self.pedir("/perguntar", {"pergunta": "oi"}, self.chefe)[0], 401)

    def test_toda_rota_da_administracao_exige_o_administrador(self):
        ana, livres, conferidas = self.entrar(ANA), {"/eu", "/entrar", "/sair"}, 0
        corpo = {"acao": "desativar", "ids": [1], "email": "x@y.com", "empresa": self.a, "papel_empresa": True, "ativa": True,
                 "confirmacao": "apagar", "nome": "x", "texto": "x", "alma": "x", "conta": BETO}
        for rota in rotas_da_administracao.rotas.routes:
            caminho = rota.path.removeprefix("/admin")
            if caminho in livres:
                continue
            caminho = re.sub(r"{\w+:path}", BETO, re.sub(r"{\w+:int}", str(self.a), caminho))
            for cookie in ("", ana):
                with self.subTest(caminho=caminho, cookie=bool(cookie)):
                    self.assertEqual(self.pedir(f"/admin{caminho}", corpo if "POST" in rota.methods else None, cookie)[0], 401)
            conferidas += 1
        self.assertGreaterEqual(conferidas, 36)
        self.assertIsNotNone(usuarios.hash_guardado(BETO))

    def test_o_banco_tambem_recusa_quem_nao_e_administrador(self):
        for funcao, valores in (
            ("admin_criar_conta", ("x@y.com", "h", self.a)), ("admin_salvar_conta", (BETO, "x", BETO, True, True)),
            ("admin_mudar_senha", (BETO, "h", False)), ("admin_apagar", ("contas", [BETO])), ("admin_mudar_senha_de_administrador", (CHEFE, "h")), ("admin_agir_nas_contas", ([BETO], "desativar")),
            ("admin_salvar_empresa", (self.a, "x", True)), ("admin_ativar_empresas", ([self.a], False)), ("admin_criar_convite", ("h", 1, self.a))):
            lugares = ", ".join(["%s"] * (len(valores) + 1))
            for quem in (ANA, "ninguem@x.com"):
                with self.subTest(funcao=funcao, quem=quem), self.assertRaisesRegex(psycopg.Error, "Só o administrador"):
                    with armazem.conectar(ORACULO, armazem.USUARIO, armazem.SENHA) as aberta:
                        aberta.execute(f"SELECT {funcao}({lugares})", (quem, *valores))

    def test_senha_errada_bloqueia_so_esta_porta_e_o_cookie_e_protegido(self):
        for parte in ("HttpOnly", "samesite=strict", "path=/api/admin"):
            self.assertIn(parte.lower(), self.cookie_inteiro.lower())
        for _ in range(sessoes.MAXIMO_DE_SENHAS_ERRADAS):
            self.assertEqual(self.pedir("/entrar", {"nome": CHEFE, "senha": "errada"})[0], 401)
        self.entrar(CHEFE, "/admin")  # errar no chat nao tranca a administracao
        for _ in range(sessoes.MAXIMO_DE_SENHAS_ERRADAS):
            self.assertEqual(self.pedir("/admin/entrar", {"nome": CHEFE, "senha": "errada"})[0], 401)
        self.assertEqual(self.pedir("/admin/entrar", {"nome": CHEFE, "senha": SENHA})[0], 429)

    def test_a_sessao_acaba_sem_uso_ao_sair_e_ao_trocar_a_senha(self):
        outra = self.entrar(CHEFE, "/admin")
        self.admin("/senha", {"atual": "errada", "nova": "outra senha longa"}, 400)
        self.admin("/senha", {"atual": SENHA, "nova": "curta"}, 400)
        self.admin("/senha", {"atual": SENHA, "nova": "outra senha longa"})
        self.assertEqual(self.pedir("/admin/eu", cookie=self.chefe)[1]["email"], CHEFE)
        self.assertIsNone(self.pedir("/admin/eu", cookie=outra)[1])  # as outras caem
        self.assertTrue(administradores.conferir(CHEFE, "outra senha longa"))
        sessao, = sessoes_do_administrador.ABERTAS.values()
        sessao.usada -= sessoes_do_administrador.SEM_USO
        self.admin("/totais", espera=401)
        self.chefe = self.entrar(CHEFE, "/admin", "outra senha longa")
        self.pedir("/admin/sair", {}, self.chefe)
        self.admin("/totais", espera=401)

    # ---------- as listas

    def test_listas_buscam_filtram_ordenam_e_nunca_mostram_segredo(self):
        with mock.patch.object(armazem, "conexao", side_effect=AssertionError("o menu nao le o banco")):
            self.assertEqual([s["nome"] for s in secoes.para_a_tela()], list(secoes.SECOES))
        self.assertEqual(self.admin("/totais")["contas"], 3)
        self.assertEqual(self.ids("contas"), [ANA, BETO, ZECA])
        self.assertEqual(self.ids("contas", o="-usuario"), [ZECA, BETO, ANA])
        self.assertEqual(self.ids("contas", o="-memorias")[0], BETO)
        self.assertEqual(self.ids("contas", q="A.COM be"), [BETO])
        self.assertEqual(self.ids("contas", papel="empresa", empresa=self.a), [ANA])
        self.assertEqual(self.ids("contas", situacao="nao"), [])
        for busca, achada in (("%", self.a), ("_", self.b)):  # os curingas do banco valem como letra
            self.assertEqual(self.ids("empresas", q=busca), [str(achada)])
        self.assertEqual(len(self.ids("memorias", q="café")), 1)
        cadastro.convidar("Oficina_B")
        convite, = self.lista("convites")["linhas"]
        self.assertEqual((convite["situacao"], convite["cria"]), ("Válido", "Conta Empresa"))
        tudo = json.dumps([self.lista(secao) for secao in secoes.SECOES] + [self.ficha("contas", ANA)])
        codigo = cadastro._executar("SELECT codigo_hash FROM convites")[0][0]
        for segredo in (self.hash, codigo, "senha_hash"):
            self.assertNotIn(segredo, tudo)

    def test_toda_coluna_ordena_e_todo_filtro_roda(self):
        cadastro._executar("INSERT INTO conexoes (empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, schemas) "
                           "VALUES (%s, 'postgresql', 'segredo.host.com', 1, 'x', 'x', 'cifrada', '{x}')", (self.a,))
        cadastro._executar("INSERT INTO filtros_da_pessoa (usuario, nome, valores, regras) VALUES (%s, 'vendedor', '{1,2}', '{\"*\": \"vendedor_id\"}')", (BETO,))
        for secao in secoes.SECOES.values():
            for coluna in secao.colunas:
                for sinal in ("", "-"):
                    with self.subTest(secao=secao.nome, ordem=sinal + coluna.nome):
                        secoes.listar(secao.nome, ordem=sinal + coluna.nome)
            for filtro in secao.filtros:
                somados = sum(secoes.listar(secao.nome, filtros={filtro.nome: opcao})["total"] for opcao in filtro.opcoes)
                self.assertEqual(somados, secoes.listar(secao.nome)["total"], (secao.nome, filtro.nome))
        banco, = self.lista("bancos")["linhas"]
        self.assertEqual(banco["tipo"], "PostgreSQL")
        self.assertNotIn("segredo.host.com", str(self.ficha("bancos", banco["id"])))
        filtro, = self.lista("filtros")["linhas"]
        self.assertEqual((filtro["valores"], filtro["regras"]), ("1, 2", "*: vendedor_id"))
        cadastro._executar("UPDATE filtros_da_pessoa SET valores = '{1,2,3,4,5,6,7}', regras = '{\"a.b\": \"x\", \"a.c\": null}'")
        filtro, = self.lista("filtros")["linhas"]  # a lista resume e avisa; a ficha mostra tudo
        self.assertEqual((filtro["valores"], filtro["regras"]), ("1, 2, 3, 4, 5 e mais 2", "2 regras"))
        ficha = self.ficha("filtros", filtro["id"])
        self.assertEqual((ficha["valores"], ficha["regras"]), ("1, 2, 3, 4, 5, 6, 7", "a.b: x, a.c: livre"))

    def test_cada_clique_traz_so_o_que_a_tela_mostra_em_poucas_consultas(self):
        beto = self.entrar(BETO)
        for secao in secoes.SECOES.values():
            with self.subTest(secao=secao.nome), self.consultas() as feitas:
                self.assertEqual(set(self.lista(secao.nome)), {"linhas", "total", "por_pagina"})
                self.assertEqual(len(feitas), 2)  # quem pede e a lista: com uma pagina so, nem conta de novo
        with self.consultas() as feitas:
            self.assertEqual(self.lista("memorias", empresa=self.a)["empresa"], "Padaria 100%")
            self.assertEqual(len(feitas), 3)
        for pedir in (lambda: self.admin("/totais"), lambda: self.ficha("contas", BETO), lambda: self.ficha("empresas", self.a)):
            with self.consultas() as feitas:
                pedir()
            self.assertEqual(len(feitas), 2)
        self.assertTrue(self.ficha("contas", BETO)["sessao_aberta"] and beto)

    def test_o_painel_da_empresa_nao_faz_uma_consulta_por_pessoa(self):
        cadastro._executar("INSERT INTO filtros_da_pessoa (usuario, nome, valores, regras) VALUES "
                           "(%s, 'vendedor', '{1,2}', '{\"*\": \"vendedor_id\"}'), (%s, 'filial', '{9}', '{\"*\": \"filial\"}')", (BETO, BETO))
        with armazem.como(ANA):
            with self.consultas() as antes:
                gestao.painel()
            for n in range(5):
                cadastro._executar("SELECT criar_conta(%s, %s, %s, false)", (f"p{n}@a.com", self.hash, self.a))
            with self.consultas() as depois:
                pessoas = {pessoa["usuario"]: pessoa for pessoa in gestao.painel()["pessoas"]}
        self.assertEqual((len(depois), len(pessoas)), (len(antes), 7))
        self.assertEqual(pessoas[BETO]["filtros"], [{"nome": "filial", "valores": ["9"], "regras": {"*": "filial"}},
                                                    {"nome": "vendedor", "valores": ["1", "2"], "regras": {"*": "vendedor_id"}}])
        self.assertEqual(pessoas[ANA]["filtros"], [])

    def test_paginas_e_pedidos_inventados(self):
        cadastro._executar("INSERT INTO lembrancas (usuario, tipo, texto) SELECT %s, 'fato', 'n' || g FROM generate_series(1, 60) g", (ANA,))
        primeira, segunda = (self.lista("memorias", p=p, empresa=self.a) for p in (1, 2))
        self.assertEqual((primeira["total"], len(primeira["linhas"]), len(segunda["linhas"])), (62, 50, 12))
        self.assertFalse({l["id"] for l in primeira["linhas"]} & {l["id"] for l in segunda["linhas"]})
        self.assertEqual(self.lista("memorias", p=9)["total"], 62)  # pagina que nao existe: vazia, e o total certo
        self.lista("usuarios", 404)
        for endereco in ({"o": "senha_hash"}, {"o": "u.nome; DROP"}, {"situacao": "x"}, {"inventado": "x"}, {"empresa": "1 OR 1=1"}):
            with self.subTest(endereco=endereco):
                self.lista("contas", 404, **endereco)
        self.lista("bancos", 404, papel="empresa")  # o filtro e de outra secao
        for secao, registro in (("convites", "x"), ("empresas", "x"), ("empresas", 9999), ("contas", "sumida@x.com")):
            with self.subTest(secao=secao, registro=registro):
                self.ficha(secao, registro, 404)
        for secao, ids in (("contas", [BETO]), ("empresas", [self.a]), ("memorias", [1])):
            self.admin(f"/{secao}/acao", {"acao": "apagar", "ids": ids}, 404)
        self.lista("contas", 400, p=0)

    def test_e_mail_com_barra_ou_nome_antigo_igual_a_uma_rota_abre_a_propria_ficha(self):
        for conta in ("a/b@x.com", "acao", "criar"):
            cadastro._executar("INSERT INTO usuarios (nome, senha_hash, empresa_id) VALUES (%s, %s, %s)", (conta, self.hash, self.a))
            with self.subTest(conta=conta):
                self.assertEqual(self.ficha("contas", conta)["usuario"], conta)
                self.assertIn("senha_nova", self.admin(f"/contas/{urllib.parse.quote(conta, safe='')}/senha", {}))

    # ---------- as mudancas

    def test_conta_nova_e_sempre_empresa_com_senha_provisoria(self):
        dados = self.admin("/contas/criar", {"email": " Nova@B.com ", "empresa": self.b})
        status, eu, _ = self.pedir("/entrar", {"nome": "nova@b.com", "senha": dados["senha_nova"]})
        self.assertEqual((status, eu["gestor"], eu["senha_provisoria"]["por"]), (200, True, "O administrador do Oráculo"))
        self.assertNotIn(CHEFE, str(eu))  # o e-mail de quem administra nao aparece para ninguem
        for email, empresa in (("nova@b.com", self.b), (CHEFE, self.b), ("sem-arroba", self.b), ("x@y.com", 9999)):
            with self.subTest(email=email):
                self.admin("/contas/criar", {"email": email, "empresa": empresa}, 400)

    def salvar(self, espera=200, conta=BETO, **mudou):
        return self.admin(f"/contas/{conta}/salvar", {"nome": "Beto", "email": BETO, "papel_empresa": False, "ativa": True, **mudou}, espera)

    def test_o_formulario_da_conta_grava_tudo_ou_nada(self):
        beto = self.entrar(BETO)
        self.salvar(400, nome="Outro", email=ANA)  # o e-mail ja e de outra
        self.salvar(400, nome="Outro", email=CHEFE)
        self.assertIsNone(usuarios.apelido(BETO))  # nem o nome ficou
        self.salvar(400, email="novo@a.com", ativa=False)
        self.assertEqual(self.salvar(papel_empresa=True, email="Novo@a.com"), {"id": "novo@a.com"})
        self.assertIsNone(self.pedir("/eu", cookie=beto)[1])  # entra de novo com o e-mail novo
        ficha = self.ficha("contas", "novo@a.com")
        self.assertEqual((ficha["nome"], ficha["papel_empresa"], ficha["memorias"], len(ficha["papeis"])), ("Beto", True, 2, 1))
        novo = self.entrar("novo@a.com")
        self.assertTrue(self.ficha("contas", "novo@a.com")["sessao_aberta"])
        self.salvar(conta="novo@a.com", email="novo@a.com", ativa=False, nome="")
        self.assertIsNone(self.pedir("/eu", cookie=novo)[1])
        ficha = self.ficha("contas", "novo@a.com")
        self.assertEqual((ficha["nome"], ficha["ativa"], ficha["papel_empresa"]), (None, False, False))

    def test_o_administrador_muda_a_senha_de_qualquer_um_menos_a_propria_por_aqui(self):
        beto, nova = self.entrar(BETO), "senha escolhida agora"
        sorteada = self.admin(f"/contas/{BETO}/senha", {})["senha_nova"]
        self.assertIsNone(self.pedir("/eu", cookie=beto)[1])  # caiu na hora
        self.assertEqual(self.pedir("/entrar", {"nome": BETO, "senha": sorteada})[1]["senha_provisoria"]["por"], "O administrador do Oráculo")
        self.admin(f"/contas/{ANA}/senha", {"nova": nova, "provisoria": False})  # conta Empresa tambem
        self.assertIsNone(self.pedir("/entrar", {"nome": ANA, "senha": nova})[1]["senha_provisoria"])
        self.assertIsNone(usuarios.conferir(ANA, SENHA))
        self.admin(f"/contas/{ANA}/senha", {"nova": "curta"}, 400)
        self.admin(f"/contas/{CHEFE}/senha", {}, 400)
        cadastro._executar("INSERT INTO administradores (email, senha_hash) VALUES ('outro@oraculo.com', %s)", (self.hash,))
        outro = self.entrar("outro@oraculo.com", "/admin")
        self.admin("/administradores/outro@oraculo.com/senha", {"nova": nova})
        self.assertIsNone(self.pedir("/admin/eu", cookie=outro)[1])
        self.assertTrue(administradores.conferir("outro@oraculo.com", nova))
        self.assertIn("Alterar senha", self.admin(f"/administradores/{CHEFE}/senha", {"nova": nova}, 400)["erro"])
        self.admin("/administradores/ninguem@x.com/senha", {}, 400)

    def apagar(self, secao, *ids, espera=200, confirmacao="apagar"):
        return self.admin(f"/{secao}/apagar", {"ids": ids, "confirmacao": confirmacao}, espera)

    def contar(self, tabela):
        return cadastro._executar(f"SELECT count(*) FROM {tabela}")[0][0]

    def test_apagar_pede_a_palavra_e_leva_so_o_que_e_da_conta(self):
        ana = self.entrar(ANA)
        for palavra in ("", "sim", ANA):
            self.apagar("contas", ANA, espera=400, confirmacao=palavra)
        self.assertEqual(self.contar("usuarios"), 3)
        self.assertEqual(self.apagar("contas", ANA, "sumida@x.com", confirmacao=" Apagar "), {"apagados": 1})  # conta Empresa tambem
        self.assertIsNone(self.pedir("/eu", cookie=ana)[1])
        self.assertEqual((self.ids("contas"), self.contar("papeis"), self.contar("lembrancas")), ([BETO, ZECA], 1, 2))
        self.apagar("contas", BETO)
        self.assertEqual((self.ids("contas"), self.contar("lembrancas")), ([ZECA], 0))
        cadastro._executar("INSERT INTO administradores (email, senha_hash) VALUES ('outro@oraculo.com', 'x')")
        self.apagar("administradores", "outro@oraculo.com", CHEFE, espera=400)  # a propria nunca: sempre sobra um
        self.assertEqual(self.apagar("administradores", "outro@oraculo.com"), {"apagados": 1})
        self.assertEqual(self.ids("administradores"), [CHEFE])

    def test_apagar_uma_empresa_leva_tudo_dela_e_nada_das_outras(self):
        cadastro.convidar("Padaria 100%"), cadastro.convidar("Oficina_B")
        for empresa in (self.a, self.b):
            self._conectar(empresa)
            memoria.mudar_texto("anotacoes", "- segredo", empresa)
        cadastro._executar("CREATE TABLE auditoria (id int PRIMARY KEY, empresa_id bigint REFERENCES empresas)")  # como no banco real
        self.addCleanup(cadastro._executar, "DROP TABLE auditoria")
        cadastro._executar("INSERT INTO auditoria VALUES (1, %s), (2, %s)", (self.a, self.b))
        beto = self.entrar(BETO)
        pasta = memoria.da_empresa(memoria.ARQUIVO_MEMORIA, self.a).parent
        self.assertTrue(pasta.exists())
        self.assertEqual(self.apagar("empresas", self.a), {"apagados": 1})
        self.assertIsNone(self.pedir("/eu", cookie=beto)[1])
        self.assertFalse(pasta.exists())
        self.assertEqual(memoria.nucleo_da_empresa(self.b)["anotacoes"], "- segredo")
        for tabela, sobrou in (("usuarios", 1), ("conexoes", 1), ("convites", 1), ("auditoria", 1), ("lembrancas", 0), ("papeis", 1), ("empresas", 1)):
            with self.subTest(tabela=tabela):
                self.assertEqual(self.contar(tabela), sobrou)

    def _conectar(self, empresa):
        cadastro._executar("INSERT INTO conexoes (empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, schemas) "
                           "VALUES (%s, 'postgresql', 'h', 1, 'x', 'x', 'cifrada', '{x}')", (empresa,))

    def test_ve_as_ias_da_nuvem_sem_o_token_e_apaga(self):
        with preparar_banco.conectar_admin(armazem.NOME_BANCO) as conexao:
            conexao.execute("INSERT INTO inteligencias (empresa_id, provedor, modelo, token_cifrado) VALUES (%s, 'openai', 'gpt-x', 'segredo-cifrado'), "
                            "(%s, 'anthropic', 'claude-x', 'segredo-cifrado')", (self.a, self.b))
        linhas = self.lista("inteligencias")["linhas"]
        self.assertEqual({(l["provedor"], l["modelo"]) for l in linhas}, {("GPT (OpenAI)", "gpt-x"), ("Claude (Anthropic)", "claude-x")})
        self.assertNotIn("segredo", str(linhas) + str(self.ficha("inteligencias", self.a)))
        self.assertEqual(self.apagar("inteligencias", self.a), {"apagados": 1})
        self.assertEqual(self.apagar("empresas", self.b), {"apagados": 1})  # leva a IA dela junto
        self.assertEqual(self.lista("inteligencias")["total"], 0)

    def test_apagar_banco_filtro_convite_e_memoria(self):
        for empresa in (self.a, self.b):
            self._conectar(empresa)
        cadastro._executar("INSERT INTO filtros_da_pessoa (usuario, nome, valores, regras) VALUES (%s, 'vendedor', '{1}', '{}')", (BETO,))
        cadastro._executar("SELECT criar_conta('livre@a.com', 'h', %s, false)", (self.a,))
        cadastro._executar("UPDATE usuarios SET ve_tudo = true WHERE nome = 'livre@a.com'")
        self.entrar(BETO)
        sessao, = sessoes.SESSOES.values()
        sessao.historico.append("linha do banco antigo")
        self.assertEqual(self.apagar("bancos", *self.ids("bancos", empresa=self.a)), {"apagados": 1})
        self.assertEqual(len(sessao.historico), 1)  # a conversa recomeca
        # outro banco pode vir depois: o que foi liberado para este nao vale mais
        self.assertEqual((self.lista("filtros", situacao="sim")["total"], self.ficha("contas", "livre@a.com")["ve_tudo"]), (0, False))
        self.assertEqual((self.ficha("contas", ANA)["ve_tudo"], self.contar("conexoes")), (True, 1))
        cadastro.convidar("Oficina_B")
        for secao in ("filtros", "convites", "memorias"):
            with self.subTest(secao=secao):
                ids = self.ids(secao)
                self.assertEqual(self.ficha(secao, ids[0])["id"], ids[0])
                self.assertEqual(self.apagar(secao, *ids), {"apagados": len(ids)})
                self.assertEqual(self.ids(secao), [])
        self.assertEqual(self.contar("usuarios"), 4)

    def test_acoes_em_varios(self):
        ana = self.entrar(ANA)
        agir = lambda secao, acao, *ids: self.admin(f"/{secao}/acao", {"acao": acao, "ids": list(map(str, ids))})["mudaram"]
        self.assertEqual(agir("contas", "desativar", ANA, BETO, "sumida@x.com"), 2)
        self.assertIsNone(self.pedir("/eu", cookie=ana)[1])
        self.assertEqual(agir("contas", "desativar", ANA), 0)
        self.assertEqual(agir("contas", "ativar", ANA, BETO), 2)
        self.assertEqual(agir("contas", "dar_empresa", ANA, BETO), 1)  # a Ana ja tinha
        self.assertEqual(agir("contas", "tirar_empresa", BETO, ZECA), 2)
        self.assertEqual(self.ids("contas", papel="empresa"), [ANA])
        zeca = self.entrar(ZECA)
        self.assertEqual(agir("empresas", "desativar", self.a, self.b), 2)
        self.assertIsNone(self.pedir("/eu", cookie=zeca)[1])
        self.assertEqual(agir("empresas", "ativar", self.a), 1)
        self.assertEqual([e["id"] for e in self.admin("/empresas/opcoes?so_ativas=true")], [self.a])  # conta nova: so nas ativas
        self.assertEqual({e["id"] for e in self.admin("/empresas/opcoes")}, {self.a, self.b})  # filtro: todas
        self.assertEqual(agir("memorias", "esquecer", *self.ids("memorias")), 2)
        self.assertEqual(self.lista("memorias", situacao="nao")["total"], 2)  # esquecida, nao apagada

    def test_empresa_nova_renomeada_e_com_o_nucleo_dela(self):
        nova = int(self.admin("/empresas/criar", {"nome": " Loja   C "})["id"])
        salvar = lambda numero, espera=200, **mudou: self.admin(f"/empresas/{numero}/salvar", {**corpo, **mudou}, espera)
        ficha = self.ficha("empresas", nova)
        self.assertEqual((ficha["nome"], ficha["alma"], ficha["anotacoes"], ficha["ativa"]), ("Loja C", "alma modelo", "", True))
        corpo = {"nome": "Loja D", "ativa": True, "alma": "alma modelo", "anotacoes": "- fecha domingo"}
        salvar(nova)
        self.assertFalse(memoria.da_empresa(memoria.ARQUIVO_ALMA, nova).exists())  # so o que mudou vira arquivo
        salvar(nova, alma="alma da D")
        self.assertEqual(memoria.nucleo_da_empresa(nova), {"alma": "alma da D", "anotacoes": "- fecha domingo"})
        self.assertEqual(memoria.nucleo_da_empresa(self.b)["alma"], "alma modelo")
        for ruim in ("oficina_b", " ", "123"):
            with self.subTest(ruim=ruim):
                self.admin("/empresas/criar", {"nome": ruim}, 400)
                salvar(nova, 400, nome=ruim)
        salvar(nova, 400, nome="Mudou", alma=" ")
        salvar(9999, 400)
        self.assertEqual(self.ficha("empresas", nova)["nome"], "Loja D")

    def test_convite_cria_a_conta_empresa(self):
        convite = self.admin("/convites/criar", {"empresa": self.b})["convite"]
        status, eu, _ = self.pedir("/cadastrar/convite", {"nome": "socia@b.com", "senha": SENHA, "convite": convite})
        self.assertEqual((status, eu["gestor"]), (200, True))
        self.assertEqual(self.lista("convites")["linhas"][0]["usado_por"], "socia@b.com")
        self.admin("/empresas/acao", {"acao": "desativar", "ids": [self.b]})
        self.admin("/convites/criar", {"empresa": self.b}, 400)

    def test_a_empresa_se_cadastra_sem_convite_sempre_numa_empresa_nova(self):
        cadastrar = lambda **mudou: self.pedir("/cadastrar/empresa", {"empresa": " Loja   Nova ", "nome": "Dona@Nova.com", "senha": SENHA, **mudou})
        for ruim in ({"empresa": " "}, {"empresa": "123"}, {"empresa": "padaria 100%"}, {"nome": "sem-arroba"}, {"nome": ANA}, {"nome": CHEFE}, {"senha": "curta"}):
            with self.subTest(ruim=ruim):
                self.assertEqual(cadastrar(**ruim)[0], 400)
        self.assertEqual((self.lista("empresas")["total"], self.lista("contas")["total"]), (2, 3))  # recusou: nada ficou pela metade
        status, eu, cabecalhos = cadastrar()
        self.assertEqual((status, eu["usuario"], eu["gestor"], eu["senha_provisoria"]), (200, "dona@nova.com", True, None))
        painel = self.pedir("/empresa", cookie=cabecalhos["Set-Cookie"].split(";")[0])[1]
        self.assertEqual((painel["empresa"], painel["conectada"], [p["usuario"] for p in painel["pessoas"]]), ("Loja Nova", False, ["dona@nova.com"]))
        self.assertEqual(self.pedir("/cadastrar/empresa", {"nome": "x@y.com", "senha": SENHA})[0], 400)

    def test_o_cadastro_aberto_tem_limite_por_hora_mesmo_com_pedidos_juntos(self):
        self._trocar(usuarios, "EMPRESAS_POR_HORA", 4)  # ja ha duas
        pedir = lambda n: self.pedir("/cadastrar/empresa", {"empresa": f"Loja {n}", "nome": f"d{n}@x.com", "senha": SENHA})[0]
        with ThreadPoolExecutor(6) as juntos:
            self.assertEqual(sorted(juntos.map(pedir, range(6))), [200, 200, 400, 400, 400, 400])
        cadastro._executar("UPDATE empresas SET criada_em = now() - interval '2 hours'")
        self.assertEqual(pedir(9), 200)

    def test_memoria_incluir_e_trocar_sem_apagar(self):
        self.admin("/memorias/criar", {"conta": ANA, "tipo": "fato", "texto": "Mora em Natal"})
        numero = self.ids("memorias", q="natal")[0]
        self.admin(f"/memorias/{numero}/salvar", {"texto": "Mora no Recife"})
        self.assertEqual([(l["texto"], bool(l["esquecida_em"])) for l in self.lista("memorias", q=ANA)["linhas"]],
                         [("Mora no Recife", False), ("Mora em Natal", True)])
        self.admin(f"/memorias/{numero}/salvar", {"texto": "x"}, 400)  # ja foi esquecida
        self.admin("/memorias/9999/salvar", {"texto": "x"}, 404)
        for ruim in ({"conta": CHEFE, "texto": "x"}, {"conta": ANA, "texto": " "}, {"conta": ANA, "tipo": "x", "texto": "x"}):
            with self.subTest(ruim=ruim):
                self.admin("/memorias/criar", ruim, 400)


if __name__ == "__main__":
    unittest.main()
