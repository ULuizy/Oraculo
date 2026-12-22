"""Chat pela web: serve a tela e responde as perguntas. Para rodar: web.bat

Escuta so neste computador (127.0.0.1); quem leva para fora e o tunel.
Cada pessoa entra com e-mail e senha e tem a propria memoria. Para criar a conta
na tela e preciso um convite (usuarios.bat convite).
"""

import json
import secrets
import threading
import time
import traceback
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import (administracao, armazem, banco, chat, config, contas, internet, memoria, modelo,
                 permissoes, usuarios)

# so estes arquivos sao entregues: nenhum outro caminho do PC e alcancavel
ESTILOS = ("base", "alma", "entrada", "conversa", "painel", "trilho", "admin")
SCRIPTS = ("base", "texto", "alma", "conversa", "painel", "trilho", "conta", "admin")
ARQUIVOS = {
    "/": ("index.html", "text/html"),
    "/admin": ("admin.html", "text/html"),  # a pagina e publica; os dados, so para o administrador
    "/icone.svg": ("icone.svg", "image/svg+xml"),
    **{f"/css/{nome}.css": (f"css/{nome}.css", "text/css") for nome in ESTILOS},
    **{f"/js/{nome}.js": (f"js/{nome}.js", "text/javascript") for nome in SCRIPTS},
}
CABECALHOS_DE_SEGURANCA = (
    ("Content-Security-Policy",
     "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
)
COOKIE = "oraculo_sessao"
VALIDADE_DA_SESSAO = 12 * 3600  # segundos
ESPERA_APOS_SENHA_ERRADA = 1
MAXIMO_DE_SENHAS_ERRADAS = 5  # seguidas, no mesmo usuario
BLOQUEIO_DE_LOGIN = 300  # segundos
MAXIMO_DA_PERGUNTA = 2000  # caracteres
MAXIMO_DO_CORPO = 16_000  # bytes
SAUDACAO = "Oi{}! Eu sou o Oráculo. O que você quer descobrir hoje?"

# ha uma placa de video so: uma pergunta por vez
MODELO_OCUPADO = threading.Lock()


class Desconectou(Exception):
    """A pessoa fechou a pagina ou apertou parar."""


class Sessao:
    def __init__(self, usuario, senha_hash, apelido=None):
        self.usuario = usuario  # o e-mail (ou o nome, nas contas antigas)
        self.senha_hash = senha_hash  # se a senha mudar, a sessao deixa de valer
        self.expira = time.time() + VALIDADE_DA_SESSAO
        self.apelido = apelido
        self.saudacao = SAUDACAO.format(f", {apelido}" if apelido else "")
        # a saudacao no historico faz o modelo saber com quem fala
        self.historico = [{"role": "assistant", "content": self.saudacao}]


SESSOES = {}  # senha do cookie -> Sessao; reiniciar o servidor pede login de novo
SENHAS_ERRADAS = {}  # usuario -> horarios dos erros recentes


def erros_recentes(nome):
    limite = time.time() - BLOQUEIO_DE_LOGIN
    return [hora for hora in SENHAS_ERRADAS.get(nome, []) if hora > limite]


class TelaWeb:
    """A mesma "tela" do chat, mas cada passo vira um evento para o navegador."""

    def __init__(self, enviar):
        self.enviar = enviar

    def passo(self, titulo, chamada):
        self.enviar("etapa", titulo)

    def concluir(self, info="", falhou=False):
        pass

    def detalhe(self, texto, sql=False, sempre=False):
        if sql:
            self.enviar("sql", texto)
        elif sempre:
            self.enviar("aviso", texto)

    def escrever(self, pedaco):
        self.enviar("texto", pedaco)


def aprender(pergunta, enviar):
    """Depois de responder, guarda o que a pessoa contou e avisa o que mudou."""
    try:
        mudancas = memoria.aprender(pergunta)
    except (modelo.ErroModelo, banco.ErroBanco, ValueError, KeyError, TypeError):
        traceback.print_exc()
        enviar("aviso", "Não consegui atualizar a memória.")
        return
    if mudancas:
        enviar("memoria", "\n".join(mudancas))


def atender(sessao, pergunta, enviar):
    """Responde uma pergunta, mandando os eventos para a tela."""
    tela = TelaWeb(enviar)
    if contas.eh_comando(pergunta):  # nao passa pelo modelo: a senha nova nao vai para ele
        with armazem.como(sessao.usuario):
            resposta = contas.tratar(pergunta)
        enviar("texto", resposta.mostrar)
        enviar("fim", "")
        chat.guardar_no_historico(sessao.historico, pergunta, resposta.guardar)
        return
    if MODELO_OCUPADO.locked():
        tela.passo("Na fila, já vou te atender", "esperar()")
    with MODELO_OCUPADO, armazem.como(sessao.usuario):
        try:
            chat.garantir_modelo(tela)
            resposta = chat.responder(pergunta, tela, tuple(sessao.historico))
        except chat.ConsultaFalhou as falha:
            resposta = chat.nota_da_falha(falha)
            enviar("erro", chat.CONSULTA_FALHOU)
        except (modelo.ErroModelo, banco.ErroBanco, internet.ErroInternet) as erro:
            resposta = str(erro)
            enviar("erro", resposta)
        else:
            chat.guardar_no_historico(sessao.historico, pergunta, resposta)
            enviar("fim", "")
            aprender(pergunta, enviar)
            return
        chat.guardar_no_historico(sessao.historico, pergunta, resposta)


class Pedido(BaseHTTPRequestHandler):
    # toda resposta diz onde termina (tamanho ou pedacos): o tunel do VS Code nao
    # percebe o fim so pelo fechamento da conexao, e a pagina ficava carregando
    protocol_version = "HTTP/1.1"
    server_version = "Oraculo"
    sys_version = ""
    timeout = 30  # quem abre a conexao e nao manda nada e desligado

    def _cabecalhos(self, status, tipo, extras):
        self.send_response(status)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Connection", "close")  # um pedido por conexao
        for nome, valor in (*CABECALHOS_DE_SEGURANCA, *extras):
            self.send_header(nome, valor)
        self.end_headers()

    def _responder(self, status, tipo, conteudo, extras=()):
        self._cabecalhos(status, tipo, [("Content-Length", str(len(conteudo))), *extras])
        self.wfile.write(conteudo)

    def _pedaco(self, dados):
        """Um pedaco da resposta aos poucos; vazio encerra a resposta."""
        self.wfile.write(b"%X\r\n%s\r\n" % (len(dados), dados))
        self.wfile.flush()

    def _json(self, status, dados, extras=()):
        self._responder(status, "application/json", json.dumps(dados).encode("utf-8"), extras)

    def _erro(self, status, mensagem):
        self._json(status, {"erro": mensagem})

    def _token(self):
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        return cookie.value if cookie else ""

    def _sessao(self):
        sessao = SESSOES.get(self._token())
        if (sessao and sessao.expira > time.time()
                and usuarios.hash_guardado(sessao.usuario) == sessao.senha_hash):
            return sessao
        SESSOES.pop(self._token(), None)
        return None

    def _cookie(self, valor, validade):
        seguro = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return ("Set-Cookie", f"{COOKIE}={valor}; Max-Age={validade}; Path=/; "
                              f"HttpOnly; SameSite=Strict{seguro}")

    def _ler_corpo(self):
        """O JSON enviado pela tela. Devolve None se ja respondeu com erro."""
        # exigir JSON impede que um formulario de outro site mande pedidos
        if self.headers.get_content_type() != "application/json":
            return self._erro(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Envie JSON.")
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            if not 0 <= tamanho <= MAXIMO_DO_CORPO:
                return self._erro(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Texto grande demais.")
            corpo = json.loads(self.rfile.read(tamanho) or "{}")
        except ValueError:
            corpo = None
        if not isinstance(corpo, dict):
            return self._erro(HTTPStatus.BAD_REQUEST, "Pedido mal formado.")
        return corpo

    def do_GET(self):
        if self.path == "/api/eu":
            self._tratar(self._quem_sou)
        elif self.path in ARQUIVOS:
            self._entregar(*ARQUIVOS[self.path])
        else:
            self._erro(HTTPStatus.NOT_FOUND, "Não existe.")

    def do_POST(self):
        rotas = {"/api/entrar": self._entrar, "/api/cadastrar": self._cadastrar,
                 "/api/senha": self._trocar_senha, "/api/sair": self._sair,
                 "/api/ia": self._ia_ver, "/api/ia/texto": self._ia_texto,
                 "/api/ia/memoria": self._ia_memoria,
                 "/api/admin": self._admin_ver, "/api/admin/conta": self._admin_conta,
                 "/api/admin/mudar": self._admin_mudar, "/api/admin/apagar": self._admin_apagar,
                 "/api/perguntar": self._perguntar}
        if self.path not in rotas:
            return self._erro(HTTPStatus.NOT_FOUND, "Não existe.")
        corpo = self._ler_corpo()
        if corpo is not None:
            self._tratar(rotas[self.path], corpo)

    def _tratar(self, rota, *argumentos):
        try:
            rota(*argumentos)
        except banco.ErroBanco:
            traceback.print_exc()
            self._erro(HTTPStatus.SERVICE_UNAVAILABLE, "O Oráculo está sem o banco agora.")

    def _entregar(self, nome, tipo):
        try:
            conteudo = (config.PASTA_DO_FRONT / nome).read_bytes()
        except OSError:
            return self._erro(HTTPStatus.NOT_FOUND, f"Falta o arquivo {nome} da tela.")
        self._responder(HTTPStatus.OK, tipo, conteudo)

    def _dados_da_sessao(self, sessao):
        with armazem.como(sessao.usuario):
            administrador = permissoes.pode(permissoes.MUDAR_USUARIOS)
        return {"nome": sessao.apelido or sessao.usuario, "saudacao": sessao.saudacao,
                "administrador": administrador}

    def _quem_sou(self):
        sessao = self._sessao()
        if not sessao:
            return self._erro(HTTPStatus.UNAUTHORIZED, "Entre para conversar.")
        self._json(HTTPStatus.OK, self._dados_da_sessao(sessao))

    def _bloqueado(self, nome):
        """Responde e devolve True se o usuario errou a senha vezes demais."""
        if len(erros_recentes(nome)) < MAXIMO_DE_SENHAS_ERRADAS:
            return False
        self._erro(HTTPStatus.TOO_MANY_REQUESTS, "Muitas tentativas. Espere alguns minutos.")
        return True

    def _senha_errada(self, nome):
        SENHAS_ERRADAS[nome] = [*erros_recentes(nome), time.time()]
        time.sleep(ESPERA_APOS_SENHA_ERRADA)

    def _entrar(self, corpo):
        nome = usuarios.nome_padrao(str(corpo.get("nome", "")))
        if self._bloqueado(nome):
            return
        senha_hash = usuarios.conferir(nome, str(corpo.get("senha", "")))
        if not senha_hash:
            self._senha_errada(nome)
            return self._erro(HTTPStatus.UNAUTHORIZED, "Usuário ou senha incorretos.")
        SENHAS_ERRADAS.pop(nome, None)
        self._abrir_sessao(nome, senha_hash)

    def _cadastrar(self, corpo):
        nome, senha, convite = (str(corpo.get(c, "")) for c in ("nome", "senha", "convite"))
        try:
            senha_hash = usuarios.cadastrar(nome, senha, convite)
        except usuarios.ContaRecusada as motivo:
            time.sleep(ESPERA_APOS_SENHA_ERRADA)
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        self._abrir_sessao(usuarios.nome_padrao(nome), senha_hash)

    def _trocar_senha(self, corpo):
        sessao = self._sessao()
        if not sessao:
            return self._erro(HTTPStatus.UNAUTHORIZED, "Entre de novo para continuar.")
        if self._bloqueado(sessao.usuario):
            return
        atual, nova = str(corpo.get("atual", "")), str(corpo.get("nova", ""))
        try:
            # as outras sessoes desse usuario caem sozinhas; esta continua
            sessao.senha_hash = usuarios.trocar_senha(sessao.usuario, atual, nova)
        except usuarios.ContaRecusada as motivo:
            if isinstance(motivo, usuarios.SenhaAtualErrada):
                self._senha_errada(sessao.usuario)
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        self._json(HTTPStatus.OK, {})

    def _conta_da_ia(self, corpo, alterar):
        """(e-mail, administrador?) da memoria que a tela mostra ou muda.

        Qualquer pessoa ve a propria; so o administrador ve a de outros e altera tudo.
        """
        sessao = self._sessao()
        if not sessao:
            return self._erro(HTTPStatus.UNAUTHORIZED, "Entre de novo para continuar.")
        alvo = usuarios.nome_padrao(str(corpo.get("usuario") or sessao.usuario))
        with armazem.como(sessao.usuario):
            administrador = permissoes.pode(permissoes.EDITAR_IA)
        if (alterar or alvo != sessao.usuario) and not administrador:
            return self._erro(HTTPStatus.FORBIDDEN, "Só o administrador muda a alma e a memória.")
        if usuarios.hash_guardado(alvo) is None:
            return self._erro(HTTPStatus.NOT_FOUND, "Não existe essa conta.")
        return alvo, administrador

    def _responder_ia(self, alvo, administrador, mudancas=()):
        with armazem.como(alvo):
            dados = memoria.retrato()
        pessoas = usuarios.listar_contas() if administrador else []
        self._json(HTTPStatus.OK, {**dados, "usuario": alvo, "pode_alterar": administrador,
                                   "pessoas": pessoas, "mudancas": list(mudancas)})

    def _ia_ver(self, corpo):
        if conta := self._conta_da_ia(corpo, alterar=False):
            self._responder_ia(*conta)

    def _ia_texto(self, corpo):
        """Troca a alma ou as anotacoes: valem para todas as pessoas, so o administrador muda."""
        if not (conta := self._conta_da_ia(corpo, alterar=True)):
            return
        try:
            memoria.mudar_texto(str(corpo.get("nome", "")), str(corpo.get("texto", "")))
        except ValueError as motivo:
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        self._responder_ia(*conta)

    def _ia_memoria(self, corpo):
        if not (conta := self._conta_da_ia(corpo, alterar=True)):
            return
        try:
            with armazem.como(conta[0]):
                mudancas = memoria.mudar_item(
                    str(corpo.get("acao", "")), corpo.get("id"), str(corpo.get("tipo", "fato")),
                    str(corpo.get("texto", "")))
        except ValueError as motivo:
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        self._responder_ia(*conta, mudancas)

    def _administrador(self):
        """A sessao, se quem pede e administrador; senao responde o erro e devolve None."""
        sessao = self._sessao()
        if not sessao:
            return self._erro(HTTPStatus.UNAUTHORIZED, "Entre pelo chat para continuar.")
        with armazem.como(sessao.usuario):
            if not permissoes.pode(permissoes.MUDAR_USUARIOS):
                return self._erro(HTTPStatus.FORBIDDEN, "Só o administrador entra aqui.")
        return sessao

    def _admin_ver(self, _):
        if not (sessao := self._administrador()):
            return
        agora = time.time()
        com_sessao = {aberta.usuario for aberta in SESSOES.values() if aberta.expira > agora}
        self._json(HTTPStatus.OK, {
            "eu": sessao.usuario, "contas": administracao.contas(), "com_sessao": sorted(com_sessao),
            "convites": administracao.convites(),
            "so_no_pc": [{"acao": acao, "comando": comando} for acao, comando in administracao.SO_NO_PC],
        })

    def _responder_ficha(self, usuario, extras=None):
        self._json(HTTPStatus.OK, {
            "usuario": usuario, "papeis": administracao.historico_dos_papeis(usuario),
            "memoria": administracao.memoria_completa(usuario), **(extras or {})})

    def _admin_conta(self, corpo):
        if self._administrador():
            self._responder_ficha(usuarios.nome_padrao(str(corpo.get("usuario", ""))))

    def _admin_mudar(self, corpo):
        """Muda nome, e-mail ou senha de uma conta, com as regras do comando /usuario."""
        if not (sessao := self._administrador()):
            return
        alvo = usuarios.nome_padrao(str(corpo.get("usuario", "")))
        campo = str(corpo.get("campo", ""))
        try:
            with armazem.como(sessao.usuario):
                mudanca = contas.mudar(alvo, campo, str(corpo.get("valor", "")))
        except usuarios.ContaRecusada as motivo:
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        if alvo == sessao.usuario:  # a propria conta: esta sessao acompanha a mudanca
            sessao.usuario = mudanca.conta
            sessao.apelido = mudanca.valor if campo == "nome" else sessao.apelido
        # a senha gerada vai so nesta resposta: nao fica em lugar nenhum
        self._responder_ficha(mudanca.conta, {"senha_nova": mudanca.valor} if campo == "senha" else None)

    def _admin_apagar(self, corpo):
        """Apaga uma conta para sempre; as sessoes dela caem junto."""
        if not (sessao := self._administrador()):
            return
        alvo = usuarios.nome_padrao(str(corpo.get("usuario", "")))
        try:
            with armazem.como(sessao.usuario):
                contas.apagar(alvo, str(corpo.get("confirmacao", "")))
        except usuarios.ContaRecusada as motivo:
            return self._erro(HTTPStatus.BAD_REQUEST, str(motivo))
        for token in [token for token, aberta in SESSOES.items() if aberta.usuario == alvo]:
            del SESSOES[token]
        self._json(HTTPStatus.OK, {"apagada": alvo})

    def _abrir_sessao(self, nome, senha_hash):
        token = secrets.token_urlsafe(32)
        sessao = SESSOES[token] = Sessao(nome, senha_hash, usuarios.apelido(nome))
        self._json(HTTPStatus.OK, self._dados_da_sessao(sessao),
                   [self._cookie(token, VALIDADE_DA_SESSAO)])

    def _sair(self, _):
        SESSOES.pop(self._token(), None)
        self._json(HTTPStatus.OK, {}, [self._cookie("", 0)])

    def _perguntar(self, corpo):
        sessao = self._sessao()
        if not sessao:
            return self._erro(HTTPStatus.UNAUTHORIZED, "Entre de novo para continuar.")
        pergunta = str(corpo.get("pergunta", "")).strip()
        if not 0 < len(pergunta) <= MAXIMO_DA_PERGUNTA:
            return self._erro(HTTPStatus.BAD_REQUEST,
                              f"Escreva até {MAXIMO_DA_PERGUNTA} caracteres.")
        # uma linha JSON por evento, enviada na hora: e o texto aparecendo aos poucos
        self._cabecalhos(HTTPStatus.OK, "application/x-ndjson",
                         [("Transfer-Encoding", "chunked"), ("X-Accel-Buffering", "no")])

        def enviar(tipo, texto):
            try:
                linha = json.dumps({"tipo": tipo, "texto": texto}) + "\n"
                self._pedaco(linha.encode("utf-8"))
            except OSError as erro:  # nao e OSError para o modelo nao confundir
                raise Desconectou from erro

        try:
            atender(sessao, pergunta, enviar)
        except Desconectou:
            return
        except Exception:  # o servidor nao pode cair por uma pergunta
            traceback.print_exc()
            enviar("erro", "Algo deu errado aqui. Tente de novo.")
        self._pedaco(b"")


class Servidor(ThreadingHTTPServer):
    # no Windows, reusar o endereco deixaria dois servidores na mesma porta
    allow_reuse_address = False
    daemon_threads = True


def main():
    if not (config.PASTA_DO_FRONT / "index.html").exists():
        raise SystemExit(f"Não achei a tela em {config.PASTA_DO_FRONT}.")
    chat.ligar_servicos()
    try:
        servidor = Servidor(("127.0.0.1", config.PORTA_WEB), Pedido)
    except OSError as erro:
        raise SystemExit(f"A porta {config.PORTA_WEB} está ocupada ({erro}). "
                         "Feche o outro servidor ou mude PORTA_WEB em app/config.py.")
    print(f"Oráculo na web: http://localhost:{config.PORTA_WEB}  (Ctrl+C para parar)")
    print("Crie quem pode entrar com: usuarios.bat criar EMAIL")
    with servidor:
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            print("Servidor parado.")


if __name__ == "__main__":
    main()
