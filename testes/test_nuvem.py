"""As IAs da nuvem, com as bibliotecas de verdade falando com um provedor de mentira neste PC.

Nenhum pedido sai do computador e nenhum token e de verdade.
"""

import functools
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from app.api import sessoes, transmissao
from app.nucleo import armazem, cofre, conexoes, decisao, gestao, inteligencias, modelo, usuarios
from app.nucleo.provedores import PROVEDORES
from app.nucleo.provedores.familia_openai import FamiliaOpenAI
from app.nucleo.provedores.formato import esquema_estrito, ler_json
from scripts import preparar_banco
from testes import test_empresas
from testes.test_empresas import ANA, BETO, ORACULO, ZECA

TOKEN, OUTRO_TOKEN = "token-de-mentira-bem-comprido", "outro-token-de-mentira-comprido"
FORMATO = {"type": "object", "properties": {"lista": {"type": "array", "items": {"type": "string"}, "maxItems": 5}}, "required": ["lista"]}
CAIU = 0, None  # a conexao fecha sem resposta
CERTO = '{"certo": true, "lista": []}'  # o que o provedor de mentira responde quando pedem JSON
LISTAS = {  # o que cada provedor devolve ao pedir os modelos, com alguns que nao servem
    "openai": {"object": "list", "data": [{"id": nome, "object": "model", "created": n, "owned_by": "openai"} for n, nome in enumerate((
        "gpt-3.5-turbo", "gpt-4", "gpt-4o", "gpt-4o-audio-preview", "o3", "gpt-image-1", "text-embedding-3-small", "gpt-6-luna",
        "gpt-6-luna-2026-05-01", "gpt-6.3-astra"))]},
    "anthropic": {"has_more": False, "first_id": None, "last_id": None, "data": [
        {"type": "model", "id": nome, "display_name": nome.title(), "created_at": "2026-01-01T00:00:00Z", "max_input_tokens": 1, "max_tokens": 1,
         "capabilities": {"structured_outputs": {"supported": serve}}} for nome, serve in (("claude-bom", True), ("claude-velho", False))]},
    "google": {"models": [{"name": f"models/{nome}", "displayName": nome.title(), "supportedGenerationMethods": [metodo]} for nome, metodo in (
        ("gemini-4-carbon", "generateContent"), ("gemini-4-image", "generateContent"), ("gemini-embedding-2", "embedContent"),
        ("gemini-4-live", "bidiGenerateContent"), ("veo-4", "generateContent"))]},
    "xai": {"models": [{"id": "grok-4.7", "output_modalities": ["text"]}, {"id": "grok-imagine", "output_modalities": ["image"]}]},
    "deepseek": {"object": "list", "data": [{"id": "deepseek-flash", "object": "model", "owned_by": "deepseek", "name": "DeepSeek-V4.1-Flash"}]},
}
SERVEM = {
    "openai": ["gpt-6.3-astra", "gpt-6-luna", "o3", "gpt-4o"], "anthropic": ["claude-bom"], "google": ["gemini-4-carbon"], "xai": ["grok-4.7"],
    "deepseek": ["deepseek-flash"],
}

# a PelaTela troca estas por um modelo de mentira
DE_VERDADE = {"perguntar": modelo.perguntar, "escolher_ferramentas": modelo.escolher_ferramentas}


def _claude(textos, ferramentas, parou):
    yield {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": [], "stop_reason": None,
                                                "stop_sequence": None, "usage": {"input_tokens": 7, "output_tokens": 1}}}
    blocos = [({"type": "text", "text": ""}, [{"type": "text_delta", "text": t} for t in textos])] if textos else []
    blocos += [({"type": "tool_use", "id": nome, "name": nome, "input": {}}, [{"type": "input_json_delta", "partial_json": "{}"}]) for nome in ferramentas]
    for n, (bloco, pedacos) in enumerate(blocos):
        yield {"type": "content_block_start", "index": n, "content_block": bloco}
        for pedaco in pedacos:
            yield {"type": "content_block_delta", "index": n, "delta": pedaco}
        yield {"type": "content_block_stop", "index": n}
    yield {"type": "message_delta", "delta": {"stop_reason": parou or ("tool_use" if ferramentas else "end_turn"), "stop_sequence": None},
           "usage": {"output_tokens": 3}}
    yield {"type": "message_stop"}


def _familia_openai(textos, ferramentas, parou):
    for n, texto in enumerate(textos):
        yield {"type": "response.output_text.delta", "delta": texto, "item_id": "i", "output_index": 0, "content_index": 0, "sequence_number": n, "logprobs": []}
    conteudo = {"type": "refusal", "refusal": "não"} if parou == "refusal" else {"type": "output_text", "text": "".join(textos), "annotations": []}
    saida = [{"type": "message", "id": "i", "role": "assistant", "status": "completed", "content": [conteudo]}]
    saida += [{"type": "function_call", "id": nome, "call_id": nome, "name": nome, "arguments": "{}", "status": "completed"} for nome in ferramentas]
    fim = {"max_tokens": "incomplete", "failed": "failed"}.get(parou, "completed")
    yield {"type": f"response.{fim}", "sequence_number": 99, "response": {
        "id": "r", "object": "response", "created_at": 1, "model": "x", "status": fim, "output": saida, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
        "incomplete_details": {"reason": "max_output_tokens"} if fim == "incomplete" else None,
        "usage": {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}}}


def _gemini(textos, ferramentas, parou):
    uso = {"promptTokenCount": 7, "candidatesTokenCount": 2, "thoughtsTokenCount": 1}
    if parou == "failed":  # recusou antes de escrever: vem sem nenhuma resposta
        return (yield {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": uso})
    partes = [{"text": "pensando...", "thought": True}, *({"text": texto} for texto in textos), *({"functionCall": {"name": nome, "args": {}}} for nome in ferramentas)]
    for parte in partes:
        yield {"candidates": [{"content": {"role": "model", "parts": [parte]}}]}
    yield {"candidates": [{"finishReason": {"max_tokens": "MAX_TOKENS", "refusal": "SAFETY"}.get(parou, "STOP")}], "usageMetadata": uso}


RESPOSTAS = {tipo: _familia_openai for tipo in PROVEDORES} | {"anthropic": _claude, "google": _gemini}
PEDE_JSON = {  # onde cada um poe o esquema do JSON
    "anthropic": lambda corpo: corpo.get("output_config", {}).get("format", {}).get("schema"),
    "google": lambda corpo: corpo["generationConfig"].get("responseJsonSchema"),
}


def _evento(dados):
    titulo = f"event: {dados['type']}\n" if "type" in dados else ""  # o Google nao da nome aos eventos
    return f"{titulo}data: {json.dumps(dados)}\n\n"


def esquema_pedido(tipo, corpo):
    return PEDE_JSON.get(tipo, lambda corpo: corpo.get("text", {}).get("format", {}).get("schema"))(corpo)


class ComProvedorDeMentira:
    """Junte a um TestCase: todos os provedores passam a ser este servidor."""

    def setUp(self):
        super().setUp()
        self.pedidos = []  # (caminho, token, corpo)
        self.textos, self.ferramentas, self.parou = ["São ", "5."], [], None
        self.jsons = [CERTO]  # o ultimo se repete
        self.erro = None  # (codigo, corpo) no lugar da resposta, ou CAIU
        teste = self

        class Provedor(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _mandar(self, codigo, corpo, tipo="application/json"):
                if not codigo:
                    return
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("x-should-retry", "false")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def _token(self):
                return next(self.headers[nome] for nome in ("Authorization", "x-api-key", "x-goog-api-key") if self.headers[nome]).removeprefix("Bearer ")

            def _tipo(self):
                return self.path.split("/")[1]

            def do_GET(self):
                teste.pedidos.append((self.path, self._token(), None))
                if teste.erro:
                    return self._mandar(teste.erro[0], json.dumps(teste.erro[1]).encode())
                self._mandar(200, json.dumps(LISTAS[self._tipo()]).encode())

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                teste.pedidos.append((self.path, self._token(), corpo))
                if teste.erro:
                    return self._mandar(teste.erro[0], json.dumps(teste.erro[1]).encode())
                textos = teste.textos
                if esquema_pedido(self._tipo(), corpo):
                    textos = [teste.jsons.pop(0) if len(teste.jsons) > 1 else teste.jsons[0]]
                eventos = RESPOSTAS[self._tipo()](textos, teste.ferramentas, teste.parou)
                self._mandar(200, "".join(_evento(e) for e in eventos).encode(), "text/event-stream")

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Provedor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        for tipo, provedor in PROVEDORES.items():
            troca = mock.patch.object(provedor, "endereco", f"http://127.0.0.1:{servidor.server_port}/{tipo}")
            troca.start()
            self.addCleanup(troca.stop)

    def corpo(self):
        return self.pedidos[-1][2]


def em_cada_provedor(teste):
    """Roda o teste uma vez para cada provedor, com a IA dele respondendo."""
    @functools.wraps(teste)
    def rodar(self):
        for tipo, provedor in PROVEDORES.items():
            self.textos, self.ferramentas, self.parou, self.jsons, self.erro = ["São ", "5."], [], None, [CERTO], None
            with self.subTest(tipo=tipo), modelo.usar(modelo.IA(provedor, "modelo-x", TOKEN)):
                teste(self, tipo)
    return rodar


class TestaProvedores(ComProvedorDeMentira, unittest.TestCase):
    def test_a_ficha_de_cada_provedor_esta_completa(self):
        self.assertEqual((set(LISTAS), set(SERVEM)), (set(PROVEDORES), set(PROVEDORES)))  # provedor novo entra nos testes
        for tipo, provedor in PROVEDORES.items():
            self.assertTrue(all((provedor.tipo == tipo, provedor.nome, provedor.apelido, provedor.onde_criar.startswith("https://"))), tipo)

    @em_cada_provedor
    def test_recebe_a_resposta_aos_pedacos(self, tipo):
        saudacao = {"role": "assistant", "content": "Oi, Ana."}
        pedacos = []
        resposta = modelo.perguntar("instruções", "quantos?", ao_receber=pedacos.append, historico=[saudacao], temperatura=0.7)
        self.assertEqual((pedacos, resposta, modelo.ultimo_uso()), (["São ", "5."], "São 5.", (7, 3)))
        caminho, token, corpo = self.pedidos[-1]
        self.assertEqual(token, TOKEN)
        self.assertNotIn(TOKEN, caminho)
        self.assertIn("Oi, Ana.", str(corpo))
        self.assertNotIn("temperature", str(corpo))  # os modelos novos a recusam
        if tipo == "google":
            self.assertTrue(caminho.split("?")[0].endswith("/models/modelo-x:streamGenerateContent"))
            self.assertEqual([m["role"] for m in corpo["contents"]], ["user"])  # a primeira fala tem que ser da pessoa
            return
        self.assertEqual((corpo["model"], corpo["stream"]), ("modelo-x", True))
        if tipo == "anthropic":
            self.assertTrue(caminho.endswith("/v1/messages"))
            self.assertEqual([m["role"] for m in corpo["messages"]], ["user"])
        else:
            self.assertTrue(issubclass(PROVEDORES[tipo], FamiliaOpenAI) and caminho.endswith("/responses"))
            self.assertEqual(([m["role"] for m in corpo["input"]], corpo["store"]), (["assistant", "user"], False))

    @em_cada_provedor
    def test_pede_json_num_formato_que_os_provedores_aceitam(self, tipo):
        self.assertEqual(json.loads(modelo.perguntar("i", "?", formato=FORMATO))["lista"], [])
        self.assertEqual(esquema_pedido(tipo, self.corpo()), esquema_estrito(FORMATO))
        self.assertNotIn("maxItems", str(esquema_estrito(FORMATO)))
        self.assertIs(esquema_estrito(FORMATO)["additionalProperties"], False)
        self.assertIn("maxItems", str(FORMATO))  # o original nao muda

    @em_cada_provedor
    def test_json_errado_e_pedido_de_novo_uma_vez(self, tipo):
        self.jsons, antes = ["   ", '{"lista": ["a"]}'], len(self.pedidos)
        self.assertEqual(modelo.perguntar("i", "?", formato=FORMATO), '{"lista": ["a"]}')
        self.assertEqual(len(self.pedidos), antes + 2)
        self.jsons = ['{"lista": [1]}']
        with self.assertRaisesRegex(modelo.ErroModelo, "formato"):
            modelo.perguntar("i", "?", formato=FORMATO)

    def test_confere_o_json(self):
        self.assertEqual(ler_json('```json\n{"lista": []}\n```', FORMATO), '{"lista": []}')
        for ruim in ("", "oi", "[]", "{}", '{"lista": "a"}', '{"lista": [null]}', '{"lista": ['):
            self.assertIsNone(ler_json(ruim, FORMATO), ruim)
        inteiros = {"type": "array", "items": {"type": "integer"}}
        self.assertIsNone(ler_json('{"n": [true]}', {"type": "object", "properties": {"n": inteiros}, "required": ["n"]}))

    @em_cada_provedor
    def test_pede_ferramentas_e_para_cedo_se_comecar_a_responder(self, tipo):
        self.textos, self.ferramentas = ["Vou olhar."], [decisao.BANCO, decisao.INTERNET]
        self.assertEqual(modelo.escolher_ferramentas("i", "?", decisao.FERRAMENTAS), [decisao.BANCO, decisao.INTERNET])
        for nome in decisao.FERRAMENTAS:
            self.assertIn(nome, str(self.corpo()["tools"]))
        self.textos = ["palavra " * 5] * 50
        self.assertEqual(modelo.escolher_ferramentas("i", "?", decisao.FERRAMENTAS), [])

    @em_cada_provedor
    def test_resposta_cortada_e_recusa_nunca_passam_caladas(self, tipo):
        self.parou, pedacos = "max_tokens", []
        self.assertTrue(modelo.perguntar("i", "?", ao_receber=pedacos.append).endswith(modelo.CORTADA))
        self.assertEqual(pedacos[-1], modelo.CORTADA)
        with self.assertRaisesRegex(modelo.ErroModelo, "grande demais"):
            modelo.perguntar("i", "?", formato=FORMATO)
        for parou in ("refusal", "schema_enforcement_failed" if tipo == "anthropic" else "failed"):
            self.parou = parou
            with self.assertRaises(modelo.ErroModelo):
                modelo.perguntar("i", "?")

    @em_cada_provedor
    def test_os_erros_dizem_o_que_fazer_e_nunca_mostram_o_token(self, tipo):
        def erro(mensagem, **mais):
            return {"error": {"message": f"{mensagem} {TOKEN}", **mais}}

        for codigo, corpo, esperado in (
            (401, erro("bad key"), "recusou o token"), (400, erro("Please pass a valid API key"), "recusou o token"),
            (400, {"code": "invalid-argument", "error": "Incorrect API key provided."}, "recusou o token"),  # o Grok, em 23/12/2026
            (400, erro("This API key is not scoped to a workspace, so this request must include"), "escolhendo um workspace"),
            (403, erro("x"), "permissão"), (404, erro("x"), "não existe mais"), (402, erro("x"), "créditos"),
            (429, erro("x"), "Muitos pedidos"), (429, erro("x", code="insufficient_quota"), "créditos"),
            (400, erro("Your credit balance is too low"), "créditos"), (400, erro("x"), "erro 400"),
        ):
            self.erro = codigo, corpo
            with self.assertRaisesRegex(modelo.ErroModelo, esperado) as falha:
                modelo.perguntar("i", "?")
            self.assertNotIn(TOKEN, str(falha.exception))
        self.assertNotIn(TOKEN, repr(modelo.IA(PROVEDORES["openai"], "x", TOKEN)))

    def test_provedor_fora_do_ar(self):
        for tipo, provedor in PROVEDORES.items():
            with self.subTest(tipo=tipo), mock.patch("time.sleep"):
                self.erro = 500, {}
                with self.assertRaisesRegex(modelo.ErroModelo, "erro 500"):
                    provedor.listar(TOKEN)
                self.erro = CAIU
                with self.assertRaisesRegex(modelo.ErroModelo, "Não consegui falar"):
                    provedor.listar(TOKEN)

    def test_lista_so_os_modelos_que_servem(self):
        for tipo, provedor in PROVEDORES.items():
            with self.subTest(tipo=tipo):
                self.assertEqual([m.id for m in provedor.listar(TOKEN)], SERVEM[tipo])

    @em_cada_provedor
    def test_o_modelo_sabe_qual_ele_e(self, tipo):
        self.assertEqual(modelo.quem_responde(), f"modelo-x, {PROVEDORES[tipo].nome}")
        self.assertIn(f"agora: modelo-x, {PROVEDORES[tipo].nome}. Ele roda na nuvem", modelo.apresentacao())
        self.assertNotIn(modelo.MODELO, modelo.apresentacao())
        with modelo.usar(None):
            self.assertIn(f"agora: {modelo.MODELO} (local). Ele roda no servidor do Oráculo", modelo.apresentacao())

    def test_fora_do_bloco_quem_responde_e_a_ia_local(self):
        with modelo.usar(modelo.IA(PROVEDORES["openai"], "x", TOKEN)):
            self.assertTrue(modelo.na_nuvem())
            outra = []
            linha = threading.Thread(target=lambda: outra.append(modelo.na_nuvem()))  # nao vaza para outra pergunta
            linha.start()
            linha.join()
        self.assertEqual((modelo.na_nuvem(), outra), (False, [False]))


class TestaIaDaEmpresa(ComProvedorDeMentira, test_empresas.PelaTela):
    """O caminho inteiro por HTTP: a empresa escolhe, os funcionarios usam e a outra empresa nem fica sabendo."""

    def setUp(self):
        super().setUp()
        conexoes._tentativas.clear()
        self.addCleanup(self._limpar)

    @staticmethod
    def _limpar():
        with preparar_banco.conectar_admin(ORACULO) as conexao:
            conexao.execute("DELETE FROM inteligencias")

    def escolher(self, email=ANA, tipo="anthropic", token=TOKEN, nome="claude-bom"):
        cookie = self.entrar(email)
        with mock.patch.multiple(modelo, **DE_VERDADE):  # o teste antes de guardar vai ate o provedor
            status, texto, _ = self.pedir("/empresa/ia/escolher", {"provedor": tipo, "token": token, "modelo": nome}, cookie)
        return status, json.loads(texto)

    def test_escolhe_e_o_token_fica_no_cofre(self):
        cookie = self.entrar(ANA)
        self.assertIsNone(json.loads(self.pedir("/empresa/ia", cookie=cookie)[1])["atual"])
        lista = json.loads(self.pedir("/empresa/ia/modelos", {"provedor": "anthropic", "token": TOKEN}, cookie)[1])
        self.assertEqual([m["id"] for m in lista["modelos"]], ["claude-bom"])
        status, dados = self.escolher()
        self.assertEqual((status, dados["atual"]["modelo"]), (200, "claude-bom"))
        self.assertNotIn(TOKEN, str(dados))
        with preparar_banco.conectar_admin(ORACULO) as conexao:
            (empresa, cifrado), = conexao.execute("SELECT empresa_id, token_cifrado FROM inteligencias").fetchall()
        self.assertNotIn(TOKEN, cifrado)
        self.assertEqual(cofre.abrir(cifrado, f"IA da empresa {empresa}"), TOKEN)
        with self.assertRaises(Exception):
            cofre.abrir(cifrado, f"IA da empresa {empresa + 1}")  # copiado para outra empresa, nao abre

    def test_escolhe_qualquer_um_dos_provedores(self):
        cookie = self.entrar(ANA)
        for tipo, (nome, *_) in SERVEM.items():
            with self.subTest(tipo=tipo):
                conexoes._tentativas.clear()
                status, dados = self.escolher(tipo=tipo, token="AQ.token-com-ponto_e-traco", nome=nome)
                self.assertEqual((status, dados["atual"] and dados["atual"]["provedor"]), (200, tipo), dados)
                self.assertEqual(json.loads(self.pedir("/eu", cookie=cookie)[1])["ia"], f"{nome}, {PROVEDORES[tipo].nome}")

    def test_token_do_tipo_errado_nem_sai_daqui(self):
        for tipo, token, motivo in (("anthropic", "sk-ant-oat01-mentira-1234567890", "login do Claude Code"),
                                    ("anthropic", "sk-ant-admin01-mentira-1234567890", "administração"), ("xai", "gsk_mentira1234567890", "com Q")):
            status, dados = self.escolher(tipo=tipo, token=token)
            self.assertEqual(status, 400)
            self.assertIn(motivo, dados["erro"])
        self.assertEqual(self.pedidos, [])

    def test_modelo_que_nao_responde_em_json_nao_e_guardado(self):
        self.jsons = ["não sei fazer isso"]
        status, dados = self.escolher()
        self.assertEqual(status, 400)
        self.assertIn("formato", dados["erro"])
        with armazem.como(ANA):
            self.assertIsNone(inteligencias.de_quem_fala())

    def test_token_em_branco_so_vale_para_o_mesmo_provedor(self):
        self.escolher()
        self.assertEqual(self.escolher(token="")[0], 200)
        self.assertEqual(self.pedidos[-1][1], TOKEN)
        antes = len(self.pedidos)
        self.assertEqual(self.escolher(tipo="openai", token="", nome="gpt-4o")[0], 400)
        self.assertEqual(self.escolher(ZECA, token="")[0], 400)  # nem o de outra empresa
        self.assertEqual(len(self.pedidos), antes)

    def test_so_a_conta_empresa_mexe_e_nada_ruim_e_guardado(self):
        for caminho, corpo in (("", None), ("/modelos", {"provedor": "openai", "token": TOKEN}), ("/escolher", {"provedor": "openai", "token": TOKEN, "modelo": "gpt-4o"}), ("/desligar", {})):
            self.assertEqual(self.pedir(f"/empresa/ia{caminho}", corpo, self.entrar(BETO))[0], 403)
        with armazem.como(BETO), self.assertRaises(usuarios.ContaRecusada):  # o banco tambem recusa
            gestao.chamar("escolher_ia", "openai", "gpt-4o", "x")
        self.assertEqual(self.pedidos, [])
        for ruim in ({"tipo": "outro"}, {"token": "curto"}, {"token": "com espaço e acentuação aqui"}, {"nome": "../x"}, {"nome": "a/b"}):
            self.assertEqual(self.escolher(**ruim)[0], 400)
        self.erro = 401, {"error": {"type": "authentication_error", "message": "x"}}
        status, dados = self.escolher()
        self.assertEqual(status, 400)
        self.assertIn("recusou o token", dados["erro"])
        with armazem.como(ANA):
            self.assertIsNone(inteligencias.de_quem_fala())

    def _perguntar(self, email, cookie=None):
        return [json.loads(linha) for linha in self.pedir("/perguntar", {"pergunta": "oi"}, cookie or self.entrar(email))[1].splitlines()]

    def test_cada_empresa_e_respondida_pela_sua_ia(self):
        self.escolher()
        usadas = []

        def responder(instrucoes, *_, ao_receber=None, **__):
            usadas.append(modelo._ia.get())
            self.assertIn(modelo.apresentacao(), instrucoes)  # ele sabe qual modelo e
            ao_receber("oi")
            return "oi"

        with mock.patch.object(modelo, "perguntar", responder), mock.patch.object(modelo, "escolher_ferramentas", lambda *a, **k: []), \
                mock.patch.object(modelo, "esta_carregado", lambda: self.assertIsNone(modelo._ia.get()) or True):
            do_beto, do_zeca = (self._perguntar(email) for email in (BETO, ZECA))
        self.assertEqual([ia and (ia.modelo, ia.token) for ia in usadas], [("claude-bom", TOKEN), None])
        self.assertIn({"tipo": "ia", "texto": "claude-bom, Claude (Anthropic)"}, do_beto)
        self.assertIn({"tipo": "ia", "texto": f"{modelo.MODELO} (local)"}, do_zeca)
        eu = json.loads(self.pedir("/eu", cookie=self.entrar(BETO))[1])
        self.assertEqual(eu["ia"], "claude-bom, Claude (Anthropic)")
        self.assertEqual(json.loads(self.pedir("/eu", cookie=self.entrar(ZECA))[1])["ia"], f"{modelo.MODELO} (local)")

    def test_trocar_de_ia_nao_leva_a_conversa_antiga(self):
        cookie = self.entrar(BETO)
        self._perguntar(BETO, cookie)
        sessao = next(s for s in sessoes.SESSOES.values() if s.usuario == BETO)
        self.assertGreater(len(sessao.historico), 1)
        self.escolher()
        self.assertEqual(len(sessao.historico), 1)  # so a saudacao

    def test_na_nuvem_uma_empresa_nao_espera_a_outra(self):
        self.escolher()
        with transmissao.MODELO_OCUPADO:  # a IA local esta ocupada
            self.assertEqual(self._perguntar(BETO)[-1]["tipo"], "fim")

    def test_token_que_nao_abre_vira_mensagem_e_nao_cai_na_local(self):
        self.escolher()
        with preparar_banco.conectar_admin(ORACULO) as conexao:
            conexao.execute("UPDATE inteligencias SET token_cifrado = %s", (cofre.fechar(TOKEN, "IA da empresa 999"),))
        eventos = self._perguntar(BETO)
        self.assertEqual([e["tipo"] for e in eventos], ["erro"])
        self.assertIn("token", eventos[0]["texto"])

    def test_voltar_para_a_local_apaga_o_token(self):
        self.escolher()
        self.assertIsNone(json.loads(self.pedir("/empresa/ia/desligar", {}, self.entrar(ANA))[1])["atual"])
        with preparar_banco.conectar_admin(ORACULO) as conexao:
            self.assertEqual(conexao.execute("SELECT count(*) FROM inteligencias").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()
