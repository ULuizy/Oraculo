"""A administracao (/admin) inteira, por HTTP, num PostgreSQL temporario: login a parte, listas e mudancas."""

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

from app.api import aplicacao, sessoes, sessoes_do_administrador
from app.nucleo import administracao, administradores, armazem, memoria, usuarios
from scripts import preparar_banco, preparar_memoria
from scripts import usuarios as cadastro
from testes import postgres_temporario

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
        for tabela in ("conexoes", "filtros_da_pessoa", "papeis", "lembrancas", "convites", "usuarios", "administradores", "empresas"):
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
        pedido = urllib.request.Request(self.endereco + caminho, data=None if corpo is None else json.dumps(corpo).encode(),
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

    def admin(self, caminho, corpo, espera=200):
        status, dados, _ = self.pedir(f"/admin{caminho}", corpo, self.chefe)
        self.assertEqual(status, espera, dados)
        return dados

    def lista(self, secao, **outros):
        return self.admin("/lista", {"secao": secao, **outros})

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
        from app.api.rotas import administracao as rotas
        for rota in rotas.rotas.routes:
            caminho = rota.path.removeprefix("/admin")
            if caminho in livres:
                continue
            corpo = {"secao": "contas", "id": BETO, "acao": "desativar", "ids": [BETO], "email": "x@y.com", "empresa": self.a, "usuario": BETO,
                     "papel_empresa": True, "ativa": True, "confirmacao": BETO, "nome": "x", "texto": "x", "conta": BETO}
            if caminho in ("/empresas/salvar", "/memorias/salvar"):
                corpo["id"] = None
            for cookie in ("", ana):
                with self.subTest(caminho=caminho, cookie=bool(cookie)):
                    self.assertEqual(self.pedir(f"/admin{caminho}", corpo, cookie)[0], 401)
            conferidas += 1
        self.assertGreaterEqual(conferidas, 12)
        self.assertIsNotNone(usuarios.hash_guardado(BETO))

    def test_o_banco_tambem_recusa_quem_nao_e_administrador(self):
        for funcao, valores in (
            ("admin_criar_conta", ("x@y.com", "h", self.a)), ("admin_salvar_conta", (BETO, "x", BETO, True, True)),
            ("admin_gerar_senha", (BETO, "h")), ("admin_apagar_conta", (BETO,)), ("admin_agir_nas_contas", ([BETO], "desativar")),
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
        self.admin("/totais", {}, 401)
        self.chefe = self.entrar(CHEFE, "/admin", "outra senha longa")
        self.pedir("/admin/sair", {}, self.chefe)
        self.admin("/totais", {}, 401)

    # ---------- as listas

    def test_listas_buscam_filtram_ordenam_e_nunca_mostram_segredo(self):
        with mock.patch.object(administracao.armazem, "conexao", side_effect=AssertionError("o menu nao le o banco")):
            self.assertEqual([s["nome"] for s in administracao.secoes_para_a_tela()], list(administracao.SECOES))
        self.assertEqual(self.admin("/totais", {})["contas"], 3)
        self.assertEqual(self.ids("contas"), [ANA, BETO, ZECA])
        self.assertEqual(self.ids("contas", ordem="-usuario"), [ZECA, BETO, ANA])
        self.assertEqual(self.ids("contas", ordem="-memorias")[0], BETO)
        self.assertEqual(self.ids("contas", busca="A.COM be"), [BETO])
        self.assertEqual(self.ids("contas", filtros={"papel": "empresa", "empresa": str(self.a)}), [ANA])
        self.assertEqual(self.ids("contas", filtros={"situacao": "nao"}), [])
        for busca, achada in (("%", self.a), ("_", self.b)):  # os curingas do banco valem como letra
            self.assertEqual(self.ids("empresas", busca=busca), [str(achada)])
        self.assertEqual(len(self.ids("memorias", busca="café")), 1)
        cadastro.convidar("Oficina_B")
        convite, = self.lista("convites")["linhas"]
        self.assertEqual((convite["id"], convite["situacao"], convite["cria"]), (None, "Válido", "Conta Empresa"))
        tudo = json.dumps([self.lista(secao) for secao in administracao.SECOES] + [self.admin("/registro", {"secao": "contas", "id": ANA})])
        codigo = cadastro._executar("SELECT codigo_hash FROM convites")[0][0]
        for segredo in (self.hash, codigo, "senha_hash"):
            self.assertNotIn(segredo, tudo)

    def test_toda_coluna_ordena_e_todo_filtro_roda(self):
        cadastro._executar("INSERT INTO conexoes (empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, schemas) "
                           "VALUES (%s, 'postgresql', 'segredo.host.com', 1, 'x', 'x', 'cifrada', '{x}')", (self.a,))
        cadastro._executar("INSERT INTO filtros_da_pessoa (usuario, nome, valores, regras) VALUES (%s, 'vendedor', '{1,2}', '{\"*\": \"vendedor_id\"}')", (BETO,))
        for secao in administracao.SECOES.values():
            for coluna in secao.colunas:
                for sinal in ("", "-"):
                    with self.subTest(secao=secao.nome, ordem=sinal + coluna.nome):
                        administracao.listar(secao.nome, ordem=sinal + coluna.nome)
            for filtro in secao.filtros:
                somados = sum(administracao.listar(secao.nome, filtros={filtro.nome: opcao})["total"] for opcao in filtro.opcoes)
                self.assertEqual(somados, administracao.listar(secao.nome)["total"], (secao.nome, filtro.nome))
        banco, = self.lista("bancos")["linhas"]
        self.assertEqual(banco["tipo"], "PostgreSQL")
        self.assertNotIn("segredo.host.com", str(self.admin("/registro", {"secao": "bancos", "id": banco["id"]})))
        filtro, = self.lista("filtros")["linhas"]
        self.assertEqual((filtro["valores"], filtro["regras"]), ("1, 2", "*: vendedor_id"))

    def test_paginas_e_pedidos_inventados(self):
        cadastro._executar("INSERT INTO lembrancas (usuario, tipo, texto) SELECT %s, 'fato', 'n' || g FROM generate_series(1, 60) g", (ANA,))
        primeira, segunda = (self.lista("memorias", pagina=p, filtros={"empresa": str(self.a)}) for p in (1, 2))
        self.assertEqual((primeira["total"], len(primeira["linhas"]), len(segunda["linhas"])), (62, 50, 12))
        self.assertFalse({l["id"] for l in primeira["linhas"]} & {l["id"] for l in segunda["linhas"]})
        for corpo in ({"secao": "usuarios"}, {"secao": "contas", "ordem": "senha_hash"}, {"secao": "contas", "ordem": "u.nome; DROP"},
                      {"secao": "contas", "filtros": {"situacao": "x"}}, {"secao": "contas", "filtros": {"empresa": "1 OR 1=1"}}):
            with self.subTest(corpo=corpo):
                self.admin("/lista", corpo, 404)
        for corpo in ({"secao": "convites", "id": "x"}, {"secao": "empresas", "id": "x"}, {"secao": "contas", "id": "sumida@x.com"}):
            with self.subTest(corpo=corpo):
                self.admin("/registro", corpo, 404)
        self.admin("/acao", {"secao": "contas", "acao": "apagar", "ids": [BETO]}, 404)
        self.admin("/lista", {"secao": "contas", "pagina": 0}, 400)

    # ---------- as mudancas

    def test_conta_nova_e_sempre_empresa_com_senha_provisoria(self):
        dados = self.admin("/contas/criar", {"email": " Nova@B.com ", "empresa": self.b})
        status, eu, _ = self.pedir("/entrar", {"nome": "nova@b.com", "senha": dados["senha_nova"]})
        self.assertEqual((status, eu["gestor"], eu["senha_provisoria"]["por"]), (200, True, "O administrador do Oráculo"))
        self.assertNotIn(CHEFE, str(eu))  # o e-mail de quem administra nao aparece para ninguem
        for email, empresa in (("nova@b.com", self.b), (CHEFE, self.b), ("sem-arroba", self.b), ("x@y.com", 9999)):
            with self.subTest(email=email):
                self.admin("/contas/criar", {"email": email, "empresa": empresa}, 400)

    def salvar(self, espera=200, **mudou):
        return self.admin("/contas/salvar", {"usuario": BETO, "nome": "Beto", "email": BETO, "papel_empresa": False, "ativa": True, **mudou}, espera)

    def test_o_formulario_da_conta_grava_tudo_ou_nada(self):
        beto = self.entrar(BETO)
        self.salvar(400, nome="Outro", email=ANA)  # o e-mail ja e de outra
        self.salvar(400, nome="Outro", email=CHEFE)
        self.assertIsNone(usuarios.apelido(BETO))  # nem o nome ficou
        self.salvar(400, email="novo@a.com", ativa=False)
        self.assertEqual(self.salvar(papel_empresa=True, email="Novo@a.com"), {"id": "novo@a.com"})
        self.assertIsNone(self.pedir("/eu", cookie=beto)[1])  # entra de novo com o e-mail novo
        ficha = self.admin("/registro", {"secao": "contas", "id": "novo@a.com"})
        self.assertEqual((ficha["nome"], ficha["papel_empresa"], ficha["memorias"], len(ficha["papeis"])), ("Beto", True, 2, 1))
        novo = self.entrar("novo@a.com")
        self.assertTrue(self.admin("/registro", {"secao": "contas", "id": "novo@a.com"})["sessao_aberta"])
        self.salvar(usuario="novo@a.com", email="novo@a.com", ativa=False, nome="")
        self.assertIsNone(self.pedir("/eu", cookie=novo)[1])
        ficha = self.admin("/registro", {"secao": "contas", "id": "novo@a.com"})
        self.assertEqual((ficha["nome"], ficha["ativa"], ficha["papel_empresa"]), (None, False, False))

    def test_gerar_senha_derruba_a_sessao_e_apagar_exige_o_e_mail_e_nenhum_papel(self):
        beto = self.entrar(BETO)
        nova = self.admin("/contas/senha", {"usuario": BETO})["senha_nova"]
        self.assertIsNone(self.pedir("/eu", cookie=beto)[1])
        self.assertTrue(usuarios.conferir(BETO, nova))
        self.admin("/contas/senha", {"usuario": CHEFE}, 400)
        self.admin("/contas/apagar", {"usuario": BETO, "confirmacao": "beto"}, 400)
        self.assertIn("Tire esse papel", self.admin("/contas/apagar", {"usuario": ANA, "confirmacao": ANA}, 400)["erro"])
        self.admin("/contas/apagar", {"usuario": BETO, "confirmacao": " Beto@A.com "})
        self.assertEqual((self.ids("contas"), self.lista("memorias")["total"]), ([ANA, ZECA], 0))
        self.admin("/contas/apagar", {"usuario": BETO, "confirmacao": BETO}, 400)

    def test_acoes_em_varios(self):
        ana = self.entrar(ANA)
        agir = lambda secao, acao, *ids: self.admin("/acao", {"secao": secao, "acao": acao, "ids": list(map(str, ids))})["mudaram"]
        self.assertEqual(agir("contas", "desativar", ANA, BETO, "sumida@x.com"), 2)
        self.assertIsNone(self.pedir("/eu", cookie=ana)[1])
        self.assertEqual(agir("contas", "desativar", ANA), 0)
        self.assertEqual(agir("contas", "ativar", ANA, BETO), 2)
        self.assertEqual(agir("contas", "dar_empresa", ANA, BETO), 1)  # a Ana ja tinha
        self.assertEqual(agir("contas", "tirar_empresa", BETO, ZECA), 2)
        self.assertEqual(self.ids("contas", filtros={"papel": "empresa"}), [ANA])
        zeca = self.entrar(ZECA)
        self.assertEqual(agir("empresas", "desativar", self.a, self.b), 2)
        self.assertIsNone(self.pedir("/eu", cookie=zeca)[1])
        self.assertEqual(agir("empresas", "ativar", self.a), 1)
        self.assertEqual([e["id"] for e in self.admin("/empresas", {})], [self.a])  # conta nova: so nas ativas
        self.assertEqual({e["id"] for e in self.lista("contas")["empresas"]}, {self.a, self.b})  # filtro: todas
        self.assertEqual(agir("memorias", "esquecer", *self.ids("memorias")), 2)
        self.assertEqual(self.lista("memorias", filtros={"situacao": "nao"})["total"], 2)  # esquecida, nao apagada

    def test_empresa_nova_renomeada_e_com_o_nucleo_dela(self):
        nova = self.admin("/empresas/salvar", {"nome": " Loja   C "})["id"]
        ficha = self.admin("/registro", {"secao": "empresas", "id": nova})
        self.assertEqual((ficha["nome"], ficha["alma"], ficha["anotacoes"], ficha["ativa"]), ("Loja C", "alma modelo", "", True))
        corpo = {"id": int(nova), "nome": "Loja D", "alma": "alma modelo", "anotacoes": "- fecha domingo"}
        self.admin("/empresas/salvar", corpo)
        self.assertFalse(memoria.da_empresa(memoria.ARQUIVO_ALMA, int(nova)).exists())  # so o que mudou vira arquivo
        self.admin("/empresas/salvar", {**corpo, "alma": "alma da D"})
        self.assertEqual(memoria.nucleo_da_empresa(int(nova)), {"alma": "alma da D", "anotacoes": "- fecha domingo"})
        self.assertEqual(memoria.nucleo_da_empresa(self.b)["alma"], "alma modelo")
        for ruim in ({"nome": "oficina_b"}, {"nome": " "}, {"nome": "123"}, {**corpo, "nome": "Mudou", "alma": " "}, {"id": 9999, "nome": "x", "alma": "x"}):
            with self.subTest(ruim=ruim):
                self.admin("/empresas/salvar", ruim, 400)
        self.assertEqual(self.admin("/registro", {"secao": "empresas", "id": nova})["nome"], "Loja D")

    def test_convite_cria_a_conta_empresa(self):
        convite = self.admin("/convites/criar", {"empresa": self.b})["convite"]
        status, eu, _ = self.pedir("/cadastrar", {"nome": "socia@b.com", "senha": SENHA, "convite": convite})
        self.assertEqual((status, eu["gestor"]), (200, True))
        self.assertEqual(self.lista("convites")["linhas"][0]["usado_por"], "socia@b.com")
        self.admin("/acao", {"secao": "empresas", "acao": "desativar", "ids": [str(self.b)]})
        self.admin("/convites/criar", {"empresa": self.b}, 400)

    def test_memoria_incluir_e_trocar_sem_apagar(self):
        self.admin("/memorias/salvar", {"conta": ANA, "tipo": "fato", "texto": "Mora em Natal"})
        numero = self.ids("memorias", busca="natal")[0]
        self.admin("/memorias/salvar", {"id": int(numero), "texto": "Mora no Recife"})
        self.assertEqual([(l["texto"], bool(l["esquecida_em"])) for l in self.lista("memorias", busca=ANA)["linhas"]],
                         [("Mora no Recife", False), ("Mora em Natal", True)])
        for ruim in ({"id": int(numero), "texto": "x"}, {"conta": CHEFE, "texto": "x"}, {"conta": ANA, "texto": " "}, {"conta": ANA, "tipo": "x", "texto": "x"}):
            with self.subTest(ruim=ruim):
                self.admin("/memorias/salvar", ruim, 400)


if __name__ == "__main__":
    unittest.main()
