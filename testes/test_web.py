"""Testa o servidor web de verdade (HTTP), com modelo, banco e usuarios de mentira."""

import collections
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from app import administracao, armazem, banco, chat, config, internet, memoria, modelo, usuarios, web
from testes.test_fluxo import ArmazemDeMentira

SENHA = "senha-de-teste"


class TestaWeb(unittest.TestCase):
    def setUp(self):
        self.senhas = {"ana@exemplo.com": usuarios.hash_da_senha(SENHA)}
        self.apelidos = {"ana@exemplo.com": "Ana"}
        self.donos = []  # de quem era a memoria em cada consulta a ela
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        Path(pasta.name, "index.html").write_text("<p>tela</p>", encoding="utf-8")

        self._trocar(config, "PASTA_DO_FRONT", new=Path(pasta.name))
        Path(pasta.name, "ALMA.md").write_text("Alma do projeto.", encoding="utf-8")
        self._trocar(memoria, "ARQUIVO_ALMA", new=Path(pasta.name, "ALMA.md"))
        self._trocar(memoria, "ARQUIVO_MEMORIA", new=Path(pasta.name, "MEMORIA.md"))
        self._trocar(memoria, "PASTA_DAS_VERSOES", new=Path(pasta.name, "antigas"))
        self._trocar(usuarios, "hash_guardado", new=self.senhas.get)
        self._trocar(usuarios, "apelido", new=self.apelidos.get)
        self._trocar(web, "ESPERA_APOS_SENHA_ERRADA", new=0)
        self._trocar(web, "SESSOES", new={})
        self._trocar(web, "SENHAS_ERRADAS", new={})
        self._trocar(web.Pedido, "log_message")
        self._trocar(armazem, "listar", new=self._listar)
        self._trocar(modelo, "esta_carregado", return_value=True)
        self._trocar(memoria, "aprender", return_value=["guardei: Gosta de resumo"])
        self._trocar(banco, "listar_tabelas", return_value=["produtos"])
        self._trocar(banco, "descrever_tabelas", return_value="produtos(id integer)")
        self._trocar(banco, "consultar", return_value=(["n"], [(5,)], False))
        self.perguntar = self._trocar(modelo, "perguntar", new=self._modelo)
        self._trocar(internet, "configurada", return_value=False)  # sem busca de verdade
        self._trocar(armazem, "papeis", return_value=[])
        self._trocar(armazem, "conta", return_value=("ana@exemplo.com", "Ana"))

        servidor = web.Servidor(("127.0.0.1", 0), web.Pedido)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.endereco = f"http://127.0.0.1:{servidor.server_port}"

    def _trocar(self, alvo, nome, **opcoes):
        troca = mock.patch.object(alvo, nome, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def _listar(self, historico=False):
        self.donos.append(armazem.dono())
        return []

    def _modelo(self, instrucoes, pergunta, formato=None, ao_receber=None, **_):
        if ao_receber:
            ao_receber("São ")
            ao_receber("5.")
            return "São 5."
        if "tabelas" in formato["properties"]:
            return json.dumps({"tabelas": ["produtos"]})
        return json.dumps({"consultas": ["SELECT count(*) FROM produtos"]})

    def pedir(self, caminho, corpo=None, cookie="", tipo="application/json"):
        """Devolve (status, cabecalhos, texto)."""
        dados = json.dumps(corpo).encode() if corpo is not None else None
        pedido = urllib.request.Request(
            self.endereco + caminho, data=dados,
            headers={"Content-Type": tipo, "Cookie": cookie},
        )
        try:
            with urllib.request.urlopen(pedido, timeout=10) as resposta:
                return resposta.status, resposta.headers, resposta.read().decode()
        except urllib.error.HTTPError as erro:
            with erro:
                return erro.code, erro.headers, erro.read().decode()

    def entrar(self, senha=SENHA, nome="Ana@Exemplo.com"):
        status, cabecalhos, _ = self.pedir("/api/entrar", {"nome": nome, "senha": senha})
        return status, (cabecalhos.get("Set-Cookie") or "")

    def cookie(self):
        return self.entrar()[1].split(";")[0]

    def test_sem_login_nao_conversa(self):
        for caminho, corpo in (("/api/eu", None), ("/api/perguntar", {"pergunta": "oi"})):
            with self.subTest(caminho=caminho):
                self.assertEqual(self.pedir(caminho, corpo)[0], 401)

    def test_recusa_senha_errada_e_usuario_que_nao_existe(self):
        self.assertEqual(self.entrar("errada"), (401, ""))
        self.assertEqual(self.entrar(nome="intruso"), (401, ""))

    def test_bloqueia_depois_de_muitas_senhas_erradas(self):
        for _ in range(web.MAXIMO_DE_SENHAS_ERRADAS):
            self.assertEqual(self.entrar("errada")[0], 401)
        self.assertEqual(self.entrar()[0], 429)  # nem a certa entra durante o bloqueio

    def test_criar_conta_ja_entra(self):
        def cadastrar(nome, senha, convite):
            if convite != "bom":
                raise usuarios.ContaRecusada("Convite inválido.")
            self.senhas["bia@exemplo.com"] = usuarios.hash_da_senha(senha)
            return self.senhas["bia@exemplo.com"]

        self._trocar(usuarios, "cadastrar", new=cadastrar)
        conta = {"nome": "Bia@exemplo.com", "senha": SENHA, "convite": "ruim"}
        status, _, texto = self.pedir("/api/cadastrar", conta)
        self.assertEqual((status, json.loads(texto)), (400, {"erro": "Convite inválido."}))
        status, cabecalhos, _ = self.pedir("/api/cadastrar", {**conta, "convite": "bom"})
        cookie = cabecalhos["Set-Cookie"].split(";")[0]
        self.assertEqual((status, self.pedir("/api/eu", cookie=cookie)[0]), (200, 200))

    def test_troca_a_senha_sem_derrubar_a_propria_sessao(self):
        def trocar_senha(nome, atual, nova):
            if atual != SENHA:
                raise usuarios.SenhaAtualErrada("A senha atual não confere.")
            if len(nova) < usuarios.MINIMO_DA_SENHA:
                raise usuarios.ContaRecusada("Senha curta.")
            self.senhas[nome] = usuarios.hash_da_senha(nova)
            return self.senhas[nome]

        self._trocar(usuarios, "trocar_senha", new=trocar_senha)
        cookie, outro_aparelho = self.cookie(), self.cookie()
        errada = {"atual": "x", "nova": "outra senha longa"}
        self.assertEqual(self.pedir("/api/senha", errada, cookie)[0], 400)
        certa = {**errada, "atual": SENHA}
        for _ in range(web.MAXIMO_DE_SENHAS_ERRADAS):  # senha nova fraca nao bloqueia
            self.assertEqual(self.pedir("/api/senha", {**certa, "nova": "curta"}, cookie)[0], 400)
        self.assertEqual(self.pedir("/api/senha", certa)[0], 401)  # sem sessao
        self.assertEqual(self.pedir("/api/senha", certa, cookie)[0], 200)
        self.assertEqual(self.pedir("/api/eu", cookie=cookie)[0], 200)
        self.assertEqual(self.pedir("/api/eu", cookie=outro_aparelho)[0], 401)

    def test_chama_a_pessoa_pelo_apelido(self):
        _, _, texto = self.pedir("/api/entrar", {"nome": "ana@exemplo.com", "senha": SENHA})
        self.assertEqual(json.loads(texto), {"nome": "Ana", "saudacao": web.SAUDACAO.format(", Ana"),
                                             "administrador": False})

    def test_sem_apelido_mostra_o_e_mail_e_cumprimenta_sem_nome(self):
        self.apelidos.clear()
        _, _, texto = self.pedir("/api/entrar", {"nome": "ana@exemplo.com", "senha": SENHA})
        self.assertEqual(json.loads(texto), {"nome": "ana@exemplo.com", "saudacao": web.SAUDACAO.format(""),
                                             "administrador": False})

    def test_administrador_usa_o_comando_na_web_sem_chamar_o_modelo(self):
        redefinidas = []
        self._trocar(usuarios, "redefinir_senha", new=lambda conta, nova: redefinidas.append((conta, nova)))
        self._trocar(armazem, "papeis", return_value=["administrador"])
        self._trocar(chat, "garantir_modelo", side_effect=AssertionError("o comando nao passa pelo modelo"))
        sessao = self.entrar()[1].split(";")[0]
        status, _, texto = self.pedir("/api/perguntar", {"pergunta": "/usuario bia@exemplo.com senha"}, sessao)
        eventos = [json.loads(linha) for linha in texto.splitlines()]
        (conta, nova), = redefinidas
        self.assertEqual((status, conta, [e["tipo"] for e in eventos]), (200, "bia@exemplo.com", ["texto", "fim"]))
        self.assertIn(nova, eventos[0]["texto"])
        (sessao_aberta,) = web.SESSOES.values()
        self.assertNotIn(nova, str(sessao_aberta.historico))

    def test_quem_nao_e_administrador_nao_mexe_na_conta_de_outro_pela_web(self):
        self._trocar(usuarios, "redefinir_senha", side_effect=AssertionError("nao pode"))
        status, _, texto = self.pedir("/api/perguntar", {"pergunta": "/usuario bia@exemplo.com senha"}, self.cookie())
        self.assertIn("Só o administrador", json.loads(texto.splitlines()[0])["texto"])

    def usar_memorias_por_conta(self):
        """Uma memoria de mentira para cada dono, escolhida por armazem.dono()."""
        falsos = collections.defaultdict(ArmazemDeMentira)
        for nome in ("listar", "mudar"):
            self._trocar(armazem, nome, new=lambda *a, _nome=nome, **k: getattr(
                falsos[armazem.dono()], _nome)(*a, **k))
        self.senhas["bia@exemplo.com"] = usuarios.hash_da_senha(SENHA)
        self._trocar(usuarios, "listar_contas", return_value=[
            {"usuario": "ana@exemplo.com", "nome": "Ana"}, {"usuario": "bia@exemplo.com", "nome": "Bia"}])
        return falsos

    def ia(self, caminho, corpo, cookie):
        status, _, texto = self.pedir(f"/api/ia{caminho}", corpo, cookie)
        return status, json.loads(texto)

    def test_pessoa_comum_ve_so_a_propria_alma_e_memoria_e_nao_altera(self):
        falsos = self.usar_memorias_por_conta()
        falsos["bia@exemplo.com"].mudar([], [("fato", "segredo da Bia")])
        cookie = self.cookie()
        status, dados = self.ia("", {}, cookie)
        self.assertEqual((status, dados["usuario"], dados["pode_alterar"], dados["pessoas"]),
                         (200, "ana@exemplo.com", False, []))
        self.assertEqual(dados["alma"], "Alma do projeto.")  # todos veem a alma que ja existe
        for caminho, corpo in (("", {"usuario": "bia@exemplo.com"}),
                               ("/texto", {"nome": "alma", "texto": "mude"}),
                               ("/memoria", {"acao": "incluir", "texto": "x"})):
            with self.subTest(caminho=caminho):
                self.assertEqual(self.ia(caminho, corpo, cookie)[0], 403)
        self.assertEqual(memoria.ler(memoria.ARQUIVO_ALMA), "Alma do projeto.")
        self.assertEqual(falsos["ana@exemplo.com"].itens, [])
        self.assertEqual(self.pedir("/api/ia", {}, "")[0], 401)

    def test_administrador_ve_e_muda_a_alma_e_a_memoria_de_qualquer_conta(self):
        falsos = self.usar_memorias_por_conta()
        self._trocar(armazem, "papeis", return_value=["administrador"])
        cookie = self.cookie()
        status, dados = self.ia("", {"usuario": "Bia@exemplo.com"}, cookie)
        self.assertEqual((status, dados["usuario"], dados["pode_alterar"], len(dados["pessoas"])),
                         (200, "bia@exemplo.com", True, 2))
        _, dados = self.ia("/texto", {"nome": "alma", "texto": "Seja breve."}, cookie)
        self.assertEqual(dados["alma"], "Seja breve.")  # vale para todas as pessoas
        _, dados = self.ia("/memoria", {"usuario": "bia@exemplo.com", "acao": "incluir",
                                        "tipo": "fato", "texto": "Gosta de café"}, cookie)
        self.assertEqual(dados["mudancas"], ["guardei: Gosta de café"])
        self.assertEqual(memoria.ler(memoria.ARQUIVO_ALMA), "Seja breve.")
        self.assertEqual(falsos["ana@exemplo.com"].itens, [])  # a memoria dela e a de cada um
        ident = dados["fatos"][0]["id"]
        _, dados = self.ia("/memoria", {"usuario": "bia@exemplo.com", "acao": "esquecer", "id": ident}, cookie)
        self.assertEqual(dados["fatos"], [])

    def test_a_tela_da_ia_recusa_pedido_ruim(self):
        self.usar_memorias_por_conta()
        self._trocar(armazem, "papeis", return_value=["administrador"])
        cookie = self.cookie()
        self.assertEqual(self.ia("", {"usuario": "sumida@exemplo.com"}, cookie)[0], 404)
        for corpo in ({"acao": "apagar"}, {"acao": "incluir", "texto": ""}, {"acao": "esquecer", "id": "x"}):
            with self.subTest(corpo=corpo):
                self.assertEqual(self.ia("/memoria", corpo, cookie)[0], 400)
        for corpo in ({"nome": "alma", "texto": "x" * (memoria.MAXIMO_DO_TEXTO + 1)},
                      {"nome": "alma", "texto": " "}, {"nome": "outro", "texto": "x"}):
            with self.subTest(corpo=corpo["nome"]):
                self.assertEqual(self.ia("/texto", corpo, cookie)[0], 400)

    def usar_administracao(self):
        """Dados de mentira para a tela de administracao; devolve as mudancas feitas."""
        feitas = []
        self._trocar(administracao, "contas", return_value=[
            {"usuario": "ana@exemplo.com", "nome": "Ana", "papeis": ["administrador"]},
            {"usuario": "bia@exemplo.com", "nome": "Bia", "papeis": []}])
        self._trocar(administracao, "convites", return_value=[{"situacao": "valido"}])
        self._trocar(administracao, "historico_dos_papeis", return_value=[])
        self._trocar(administracao, "memoria_completa", side_effect=lambda conta: [{"dono": conta}])
        self._trocar(usuarios, "mudar_apelido", new=lambda conta, novo: feitas.append(("nome", conta, novo)) or novo)
        self._trocar(usuarios, "mudar_email", new=lambda conta, novo: feitas.append(("email", conta, novo)) or novo)
        self._trocar(usuarios, "redefinir_senha", new=lambda conta, nova: feitas.append(("senha", conta, nova)))
        return feitas

    def admin(self, caminho, corpo, cookie):
        status, _, texto = self.pedir(f"/api/admin{caminho}", corpo, cookie)
        return status, json.loads(texto)

    def test_so_o_administrador_ve_e_usa_a_administracao(self):
        feitas = self.usar_administracao()
        cookie = self.cookie()
        for caminho, corpo in (("", {}), ("/conta", {"usuario": "bia@exemplo.com"}),
                               ("/mudar", {"usuario": "bia@exemplo.com", "campo": "senha"})):
            with self.subTest(caminho=caminho):
                self.assertEqual(self.admin(caminho, corpo, "")[0], 401)
                self.assertEqual(self.admin(caminho, corpo, cookie)[0], 403)
        self.assertEqual(feitas, [])
        self.assertEqual(json.loads(self.pedir("/api/eu", cookie=cookie)[2])["administrador"], False)

    def test_administrador_ve_tudo_e_muda_nome_e_mail_e_senha_de_outro(self):
        feitas = self.usar_administracao()
        self._trocar(armazem, "papeis", return_value=["administrador"])
        cookie = self.cookie()
        self.assertEqual(json.loads(self.pedir("/api/eu", cookie=cookie)[2])["administrador"], True)
        status, dados = self.admin("", {}, cookie)
        self.assertEqual((status, dados["eu"], len(dados["contas"]), dados["com_sessao"]),
                         (200, "ana@exemplo.com", 2, ["ana@exemplo.com"]))
        self.assertTrue(dados["so_no_pc"])
        _, ficha = self.admin("/conta", {"usuario": "Bia@exemplo.com"}, cookie)
        self.assertEqual(ficha["memoria"], [{"dono": "bia@exemplo.com"}])
        _, ficha = self.admin("/mudar", {"usuario": "bia@exemplo.com", "campo": "senha"}, cookie)
        (_, conta, senha), = feitas
        self.assertEqual((conta, ficha["senha_nova"]), ("bia@exemplo.com", senha))
        self.admin("/mudar", {"usuario": "bia@exemplo.com", "campo": "nome", "valor": "Beatriz"}, cookie)
        _, ficha = self.admin("/mudar", {"usuario": "bia@exemplo.com", "campo": "email", "valor": "b@exemplo.com"}, cookie)
        self.assertEqual((feitas[1:], ficha["usuario"]), ([("nome", "bia@exemplo.com", "Beatriz"),
                                                          ("email", "bia@exemplo.com", "b@exemplo.com")], "b@exemplo.com"))
        self.assertNotIn("senha_nova", ficha)  # a senha gerada so vem na resposta dela

    def test_administracao_recusa_a_propria_senha_e_campo_desconhecido(self):
        feitas = self.usar_administracao()
        self._trocar(armazem, "papeis", return_value=["administrador"])
        cookie = self.cookie()
        for corpo in ({"usuario": "ana@exemplo.com", "campo": "senha"},
                      {"usuario": "bia@exemplo.com", "campo": "papel", "valor": "administrador"}):
            with self.subTest(corpo=corpo):
                self.assertEqual(self.admin("/mudar", corpo, cookie)[0], 400)
        self.assertEqual(feitas, [])

    def test_mudar_o_proprio_email_na_administracao_nao_derruba_a_sessao(self):
        self.usar_administracao()
        self._trocar(armazem, "papeis", return_value=["administrador"])
        cookie = self.cookie()
        self.senhas["ana.nova@exemplo.com"] = self.senhas["ana@exemplo.com"]  # o que o banco faria
        self.admin("/mudar", {"usuario": "ana@exemplo.com", "campo": "email", "valor": "ana.nova@exemplo.com"}, cookie)
        del self.senhas["ana@exemplo.com"]
        self.assertEqual(self.pedir("/api/eu", cookie=cookie)[0], 200)
        (sessao,) = web.SESSOES.values()
        self.assertEqual(sessao.usuario, "ana.nova@exemplo.com")

    def test_administrador_apaga_conta_so_com_o_e_mail_digitado(self):
        self.usar_administracao()
        self._trocar(armazem, "papeis", side_effect=lambda: ["administrador"] if armazem.dono() == "ana@exemplo.com" else [])
        apagadas = []
        self._trocar(usuarios, "apagar_conta", new=apagadas.append)
        cookie = self.cookie()
        self.senhas["bia@exemplo.com"] = usuarios.hash_da_senha(SENHA)
        sessao_da_bia = self.entrar(nome="bia@exemplo.com")[1].split(";")[0]
        for corpo in ({"usuario": "bia@exemplo.com", "confirmacao": "bia@exemplo"},  # errado
                      {"usuario": "ana@exemplo.com", "confirmacao": "ana@exemplo.com"}):  # a propria
            with self.subTest(corpo=corpo):
                self.assertEqual(self.admin("/apagar", corpo, cookie)[0], 400)
        self.assertEqual(self.admin("/apagar", {"usuario": "bia@exemplo.com", "confirmacao": "bia@exemplo.com"},
                                    sessao_da_bia)[0], 403)  # pessoa comum nao apaga
        status, dados = self.admin("/apagar", {"usuario": "bia@exemplo.com", "confirmacao": " Bia@Exemplo.com "}, cookie)
        self.assertEqual((status, dados, apagadas), (200, {"apagada": "bia@exemplo.com"}, ["bia@exemplo.com"]))
        self.assertNotIn("bia@exemplo.com", {sessao.usuario for sessao in web.SESSOES.values()})

    def test_nao_apaga_quem_tem_papel(self):
        self.usar_administracao()
        self._trocar(armazem, "papeis", return_value=["administrador"])  # todos sao administradores
        self._trocar(usuarios, "apagar_conta", side_effect=AssertionError("nao pode"))
        status, dados = self.admin("/apagar", {"usuario": "bia@exemplo.com", "confirmacao": "bia@exemplo.com"},
                                   self.cookie())
        self.assertEqual(status, 400)
        self.assertIn("revogar", dados["erro"])

    def test_cookie_protegido(self):
        status, cookie = self.entrar()
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_responde_aos_eventos_com_a_memoria_de_quem_entrou(self):
        status, _, texto = self.pedir("/api/perguntar", {"pergunta": "quantos?"}, self.cookie())
        eventos = [json.loads(linha) for linha in texto.splitlines()]
        tipos = [evento["tipo"] for evento in eventos if evento["tipo"] != "etapa"]
        self.assertEqual(status, 200)
        self.assertEqual(tipos, ["sql", "texto", "texto", "fim", "memoria"])
        self.assertEqual(set(self.donos), {"ana@exemplo.com"})
        self.assertNotEqual(armazem.dono(), "ana")  # o terminal continua com a dele

    def test_trocar_a_senha_ou_sair_encerra_a_sessao(self):
        cookie = self.cookie()
        self.senhas["ana@exemplo.com"] = usuarios.hash_da_senha("outra")
        self.assertEqual(self.pedir("/api/eu", cookie=cookie)[0], 401)
        self.senhas["ana@exemplo.com"] = usuarios.hash_da_senha(SENHA)
        cookie = self.cookie()
        self.pedir("/api/sair", {}, cookie)
        self.assertEqual(self.pedir("/api/eu", cookie=cookie)[0], 401)

    def test_entrega_so_os_arquivos_da_tela(self):
        status, cabecalhos, texto = self.pedir("/")
        self.assertEqual((status, texto), (200, "<p>tela</p>"))
        self.assertIn("default-src 'self'", cabecalhos["Content-Security-Policy"])
        for caminho in ("/.env", "/../.env", "/app/web.py", "/%2e%2e/LLM/.env"):
            with self.subTest(caminho=caminho):
                self.assertEqual(self.pedir(caminho)[0], 404)

    def test_toda_resposta_diz_onde_termina(self):
        """Sem isso o tunel do VS Code fica esperando e a pagina nao carrega."""
        cookie = self.cookie()
        for caminho in ("/", "/api/eu", "/nada"):
            with self.subTest(caminho=caminho):
                _, cabecalhos, texto = self.pedir(caminho, cookie=cookie)
                self.assertEqual(int(cabecalhos["Content-Length"]), len(texto.encode()))
        _, cabecalhos, _ = self.pedir("/api/perguntar", {"pergunta": "quantos?"}, cookie)
        self.assertEqual(cabecalhos["Transfer-Encoding"], "chunked")

    def test_recusa_pedido_grande_vazio_ou_que_nao_e_json(self):
        cookie = self.cookie()
        grande = {"pergunta": "x" * web.MAXIMO_DO_CORPO}
        longa = {"pergunta": "x" * (web.MAXIMO_DA_PERGUNTA + 1)}
        self.assertEqual(self.pedir("/api/perguntar", grande, cookie)[0], 413)
        self.assertEqual(self.pedir("/api/perguntar", longa, cookie)[0], 400)
        self.assertEqual(self.pedir("/api/perguntar", {"pergunta": " "}, cookie)[0], 400)
        self.assertEqual(self.pedir("/api/perguntar", {}, cookie, "text/plain")[0], 415)

    def test_erro_do_modelo_vira_mensagem(self):
        cookie = self.cookie()
        with mock.patch.object(modelo, "perguntar", side_effect=modelo.ErroModelo("fechado")):
            texto = self.pedir("/api/perguntar", {"pergunta": "oi"}, cookie)[2]
        self.assertIn('"tipo": "erro", "texto": "fechado"', texto)
        self.assertFalse(web.MODELO_OCUPADO.locked())

    def test_parar_no_navegador_libera_o_modelo(self):
        def enviar(tipo, texto):
            raise web.Desconectou

        with self.assertRaises(web.Desconectou):
            web.atender(web.Sessao("ana", "x"), "oi", enviar)
        self.assertFalse(web.MODELO_OCUPADO.locked())


if __name__ == "__main__":
    unittest.main()
