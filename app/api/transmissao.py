"""A resposta chegando aos poucos: cada passo do chat vira uma linha JSON para a tela.

O chat e codigo comum (bloqueante) e roda inteiro numa linha de execucao propria, porque
armazem.como vale por linha de execucao. Uma fila leva os eventos ate o FastAPI.
"""

import asyncio
import json
import threading
import traceback
from contextlib import contextmanager

from app.nucleo import armazem, atendimento, banco, chat, contas, inteligencias, internet, memoria, modelo

# ha uma placa de video so: na IA local, uma pergunta por vez. Na nuvem, uma por sessao
MODELO_OCUPADO = threading.Lock()
# o modelo pode pensar por minutos, e o tunel derruba conexao calada
SINAL_DE_VIDA = 10  # segundos sem novidade


class Desconectou(Exception):
    """A pessoa fechou a pagina ou apertou parar."""


class TelaWeb(chat.TelaMuda):
    """A mesma "tela" do chat, mas cada passo vira um evento para o navegador."""

    def __init__(self, enviar):
        self.enviar = enviar

    def passo(self, titulo, chamada):
        self.enviar("etapa", titulo)

    def detalhe(self, texto, sql=False, sempre=False):
        if sql:
            self.enviar("sql", texto)
        elif sempre:
            self.enviar("aviso", texto)

    def escrever(self, pedaco):
        self.enviar("texto", pedaco)


def _aprender(pergunta, enviar):
    """Depois de responder, guarda o que a pessoa contou e avisa o que mudou."""
    try:
        mudancas = memoria.aprender(pergunta)
    except (modelo.ErroModelo, banco.ErroBanco, ValueError, KeyError, TypeError):
        traceback.print_exc()
        enviar("aviso", "Não consegui atualizar a memória.")
        return
    if mudancas:
        enviar("memoria", "\n".join(mudancas))


def _executar_comando(sessao, pergunta, enviar):
    """O /usuario nao passa pelo modelo: a senha nova nao vai para ele nem para o historico."""
    with armazem.como(sessao.usuario):
        resposta = contas.tratar(pergunta)
    enviar("texto", resposta.mostrar)
    enviar("fim", "")
    chat.guardar_no_historico(sessao.historico, pergunta, resposta.guardar)


@contextmanager
def _na_vez(trava, tela):
    if trava.locked():
        tela.passo("Na fila, já vou te atender", "esperar()")
    with trava:
        yield


def atender(sessao, pergunta, enviar):
    """Responde uma pergunta, mandando os eventos para a tela."""
    if contas.eh_comando(pergunta):
        return _executar_comando(sessao, pergunta, enviar)
    tela = TelaWeb(enviar)
    historico = sessao.historico  # se o gestor mudar o acesso no meio, a sessao ganha outro, vazio
    with armazem.como(sessao.usuario):
        try:
            ia = inteligencias.de_quem_fala()
        except (modelo.ErroModelo, banco.ErroBanco) as erro:
            chat.guardar_no_historico(historico, pergunta, str(erro))
            return enviar("erro", str(erro))
        with modelo.usar(ia), _na_vez(sessao.vez if ia else MODELO_OCUPADO, tela):
            enviar("ia", modelo.quem_responde())
            _responder(pergunta, tela, historico, enviar)


def _responder(pergunta, tela, historico, enviar):
    try:
        chat.garantir_modelo(tela)
        resposta = atendimento.responder(pergunta, tela, tuple(historico))
    except Desconectou:
        chat.guardar_no_historico(historico, pergunta, chat.INTERROMPIDA)
        raise
    except chat.ConsultaFalhou as falha:
        resposta = chat.nota_da_falha(falha)
        enviar("erro", chat.CONSULTA_FALHOU)
    except (modelo.ErroModelo, banco.ErroBanco, internet.ErroInternet) as erro:
        resposta = str(erro)
        enviar("erro", resposta)
    else:
        chat.guardar_no_historico(historico, pergunta, resposta)
        enviar("fim", "")
        _aprender(pergunta, enviar)
        return
    chat.guardar_no_historico(historico, pergunta, resposta)


async def _proximo(fila):
    """O proximo evento; se demorar, um "vivo", que a tela ignora."""
    try:
        return await asyncio.wait_for(fila.get(), SINAL_DE_VIDA)
    except TimeoutError:
        return {"tipo": "vivo", "texto": ""}


async def transmitir(sessao, pergunta):
    """Gera as linhas da resposta. Se a pessoa for embora, o modelo para no proximo passo."""
    fila = asyncio.Queue()
    laco = asyncio.get_running_loop()
    foi_embora = threading.Event()

    def por_na_fila(evento):
        laco.call_soon_threadsafe(fila.put_nowait, evento)

    def enviar(tipo, texto):
        if foi_embora.is_set():
            raise Desconectou
        por_na_fila({"tipo": tipo, "texto": texto})

    def trabalhar():
        try:
            atender(sessao, pergunta, enviar)
        except Desconectou:
            pass
        except Exception:  # o servidor nao pode cair por uma pergunta
            traceback.print_exc()
            por_na_fila({"tipo": "erro", "texto": "Algo deu errado aqui. Tente de novo."})
        finally:
            por_na_fila(None)

    threading.Thread(target=trabalhar, daemon=True).start()
    try:
        while (evento := await _proximo(fila)) is not None:
            yield json.dumps(evento) + "\n"
    finally:
        foi_embora.set()
