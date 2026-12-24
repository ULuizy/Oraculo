"""Tudo o que fala com a LLM passa por aqui.

Sem dizer nada, quem responde e o Ollama, que fica "escutando" neste computador, no endereco abaixo (uma
API). Dentro de "usar", quem responde e a IA da nuvem da empresa (provedores/): o resto do programa nem sabe.
"""

import http.client
import json
import urllib.error
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache

from app import config
from app.nucleo.provedores.erros import ErroModelo
from app.nucleo.provedores.formato import ler_json

MODELO = "gemma4:12b"  # para trocar de modelo, mude esta linha
ENDERECO = f"http://{config.ESTE_PC}:11434/api/chat"
ENDERECO_NA_MEMORIA = f"http://{config.ESTE_PC}:11434/api/ps"
ENDERECO_DA_FICHA = f"http://{config.ESTE_PC}:11434/api/show"
CONTEXTO = 8192  # quantos tokens o modelo considera de uma vez
MANTER_CARREGADO = "30m"  # sem uso, o modelo sai da memoria depois deste tempo
CONTEXTO_NA_NUVEM = 24000  # cabe muito mais, mas a empresa paga por token lido, a cada pergunta
RESERVA_DA_RESPOSTA = 1500  # tokens do contexto deixados livres para o modelo escrever
TENTATIVAS_DO_FORMATO = 2  # na nuvem, um modelo as vezes erra o JSON e acerta na segunda
TEXTO_SEM_PEDIDO = 80  # caracteres; passou disso, ele esta respondendo, nao pedindo ferramenta
CORTADA = "\n(Atenção: a resposta chegou ao tamanho máximo e parou aqui.)"

# cada linha de execucao tem os seus: na nuvem, varias perguntas andam ao mesmo tempo
_ia = ContextVar("ia", default=None)  # None: a local
_ultimo_uso = ContextVar("ultimo_uso", default=(0, 0))  # (tokens lidos, tokens escritos) do ultimo pedido
_historico_cortado = ContextVar("historico_cortado", default=False)  # alguma mensagem antiga deixou de caber?


@dataclass(frozen=True)
class IA:
    """A IA da nuvem de uma empresa."""

    provedor: type
    modelo: str
    token: str = field(repr=False)

    @property
    def nome(self):
        return nome_na_tela(self.provedor, self.modelo)


class _JaEstaRespondendo(Exception):
    """Era para pedir uma ferramenta, e o modelo comecou a escrever a resposta."""


def nome_na_tela(provedor, modelo):
    return f"{modelo}, {provedor.nome}"


def nome_da_local():
    return f"{MODELO} (local)"


def quem_responde():
    """O nome da IA que responde agora, nesta linha de execucao."""
    return _ia.get().nome if na_nuvem() else nome_da_local()


def apresentacao():
    """Para o proprio modelo: sozinho ele nao sabe qual e, e costuma chutar."""
    onde = ("na nuvem, com o token da empresa: as perguntas e os dados consultados vão para esse provedor" if na_nuvem()
            else "no servidor do Oráculo, pelo Ollama: as perguntas e os dados não vão para nenhum provedor de IA")
    return (f"O modelo de IA que responde por você agora: {quem_responde()}. Ele roda {onde}.\n"
            "Se perguntarem qual modelo ou IA você usa, ou se é local ou da nuvem, responda com isto, mesmo que "
            "pareça outro para você. Sem perguntarem, não toque no assunto.")


@contextmanager
def usar(ia):
    """Dentro deste bloco (e so nesta linha de execucao), quem responde e esta IA; None, a local."""
    anterior = _ia.set(ia)
    try:
        yield ia
    finally:
        _ia.reset(anterior)


def na_nuvem():
    return _ia.get() is not None


def ultimo_uso():
    return _ultimo_uso.get()


def historico_cortado():
    return _historico_cortado.get()


def comecar_pergunta():
    _historico_cortado.set(False)


def perguntar(instrucoes, pergunta, formato=None, ao_receber=None, historico=(),
              temperatura=0):
    """Envia um prompt ao modelo e devolve o texto da resposta.

    "historico" sao as mensagens anteriores da conversa.
    Com "ao_receber", o texto tambem e entregue aos pedacos (streaming).
    "temperatura" 0 e a resposta mais previsivel; acima disso, mais solta.
    A temperatura so vale na local: os modelos novos da nuvem a recusam.
    """
    if na_nuvem():
        if formato:
            return _pedir_json_na_nuvem(instrucoes, pergunta, formato, historico)
        return _conversar_na_nuvem(instrucoes, pergunta, ao_receber, historico)
    pedido = _montar_pedido(instrucoes, pergunta, historico, temperatura)
    pedido["stream"] = ao_receber is not None
    if formato:
        pedido["format"] = formato  # obriga a resposta a seguir um formato JSON

    with _abrir(ENDERECO, pedido) as resposta:
        if ao_receber:
            return _ler_aos_pedacos(resposta, ao_receber)
        dados = json.load(resposta)
        _anotar_uso(dados)
        return dados["message"]["content"].strip()


def escolher_ferramentas(instrucoes, pergunta, ferramentas, historico=()):
    """Os nomes das ferramentas que o modelo pediu. Lista vazia = nenhuma.

    "ferramentas" e {nome: para que serve}. Modelo que nao conhece ferramentas
    recebe a mesma escolha como um formato JSON.
    """
    if na_nuvem():
        return _escolher_na_nuvem(instrucoes, pergunta, ferramentas, historico)
    if not _aceita_ferramentas(MODELO):
        return _escolher_por_json(instrucoes, pergunta, ferramentas, historico)
    pedido = _montar_pedido(instrucoes, pergunta, historico)
    pedido["stream"] = True  # para parar cedo se ele comecar a responder
    pedido["tools"] = [
        {"type": "function", "function": {
            "name": nome, "description": descricao,
            "parameters": {"type": "object", "properties": {}},
        }} for nome, descricao in ferramentas.items()
    ]
    pedidas, escrito = [], 0
    with _abrir(ENDERECO, pedido) as resposta:
        for mensagem in _ler_mensagens(resposta):
            pedidas += [p["function"]["name"] for p in mensagem.get("tool_calls") or ()]
            escrito += len(mensagem.get("content") or "")
            if not pedidas and escrito > TEXTO_SEM_PEDIDO:
                break  # fechar a conexao faz o Ollama parar
    return pedidas


def _pedir_na_nuvem(instrucoes, pergunta, historico, **opcoes):
    ia = _ia.get()
    _, *mensagens = _montar_mensagens(instrucoes, pergunta, list(historico), CONTEXTO_NA_NUVEM)
    resposta = ia.provedor.pedir(ia.token, ia.modelo, instrucoes, mensagens, **opcoes)
    _ultimo_uso.set((resposta.lidos, resposta.escritos))
    return resposta


def _conversar_na_nuvem(instrucoes, pergunta, ao_receber, historico):
    resposta = _pedir_na_nuvem(instrucoes, pergunta, historico, ao_receber=ao_receber)
    if not resposta.cortada:
        return resposta.texto.strip()
    if ao_receber:
        ao_receber(CORTADA)
    return resposta.texto.strip() + CORTADA


def _pedir_json_na_nuvem(instrucoes, pergunta, formato, historico):
    for _ in range(TENTATIVAS_DO_FORMATO):
        resposta = _pedir_na_nuvem(instrucoes, pergunta, historico, formato=formato)
        if resposta.cortada:  # um JSON pela metade nao serve
            raise ErroModelo("A resposta da IA ficou grande demais. Seja mais específico.")
        if (achado := ler_json(resposta.texto, formato)) is not None:
            return achado
    raise ErroModelo("A IA não respondeu no formato pedido. Tente de novo; se continuar, escolha outro modelo.")


def _escolher_na_nuvem(instrucoes, pergunta, ferramentas, historico):
    escrito = 0

    def parar_cedo(pedaco):
        nonlocal escrito
        escrito += len(pedaco)
        if escrito > TEXTO_SEM_PEDIDO:
            raise _JaEstaRespondendo  # fecha a conexao: o provedor para, e a empresa nao paga o resto

    try:
        return list(_pedir_na_nuvem(instrucoes, pergunta, historico, ferramentas=ferramentas, ao_receber=parar_cedo).ferramentas)
    except _JaEstaRespondendo:
        return []


def _escolher_por_json(instrucoes, pergunta, ferramentas, historico):
    lista = "\n".join(f"- {nome}: {descricao}" for nome, descricao in ferramentas.items())
    formato = {
        "type": "object",
        "properties": {"ferramentas": {
            "type": "array", "items": {"type": "string", "enum": list(ferramentas)},
        }},
        "required": ["ferramentas"],
    }
    instrucoes += (f"\n\nFerramentas:\n{lista}\n"
                   'Devolva em "ferramentas" as necessárias, ou a lista vazia.')
    resposta = perguntar(instrucoes, pergunta, formato=formato, historico=historico)
    return json.loads(resposta)["ferramentas"]


@lru_cache
def _aceita_ferramentas(nome):
    """A ficha do modelo no Ollama diz se ele sabe pedir ferramentas."""
    with _abrir(ENDERECO_DA_FICHA, {"model": nome}) as resposta:
        return "tools" in json.load(resposta).get("capabilities", ())


def _montar_pedido(instrucoes, pergunta, historico, temperatura=0):
    return {
        "model": MODELO,
        "messages": _montar_mensagens(instrucoes, pergunta, list(historico)),
        "think": False,  # sem "pensar em voz alta", para responder mais rapido
        "options": {"temperature": temperatura, "num_ctx": CONTEXTO},
        "keep_alive": MANTER_CARREGADO,  # recarregar o modelo custa segundos
    }


def _anotar_uso(dados):
    _ultimo_uso.set((dados.get("prompt_eval_count", 0), dados.get("eval_count", 0)))


def esta_carregado():
    """O modelo local ja esta na memoria?"""
    with _abrir(ENDERECO_NA_MEMORIA) as resposta:
        return any(item["name"] == MODELO for item in json.load(resposta)["models"])


def carregar():
    """Coloca o modelo na memoria (um pedido sem mensagens so carrega)."""
    pedido = {
        "model": MODELO,
        "messages": [],
        "options": {"num_ctx": CONTEXTO},  # outro valor faria recarregar depois
        "keep_alive": MANTER_CARREGADO,
    }
    with _abrir(ENDERECO, pedido) as resposta:
        resposta.read()


@contextmanager
def _abrir(endereco, pedido=None):
    """Faz o pedido ao Ollama e traduz as falhas em mensagens claras."""
    requisicao = urllib.request.Request(
        endereco,
        data=json.dumps(pedido).encode("utf-8") if pedido else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(requisicao, timeout=300) as resposta:
            yield resposta
    except urllib.error.HTTPError as erro:  # o Ollama respondeu, mas com erro
        raise ErroModelo(
            f"O Ollama recusou o pedido (erro {erro.code}). "
            f"O modelo {MODELO} está instalado?"
        ) from erro
    except (OSError, http.client.HTTPException) as erro:  # sem resposta ou cortada
        raise ErroModelo("Não consegui falar com o Ollama. Ele está aberto?") from erro


def _montar_mensagens(instrucoes, pergunta, historico, contexto=CONTEXTO):
    """Junta tudo, esquecendo as mensagens mais antigas se nao couber.

    1 token tem uns 3 caracteres. Melhor avisar do que deixar o Ollama cortar calado.
    """
    fixo = len(instrucoes) + len(pergunta)
    limite = (contexto - RESERVA_DA_RESPOSTA) * 3
    while historico and fixo + sum(len(m["content"]) for m in historico) > limite:
        del historico[:2]  # a pergunta e a resposta mais antigas
        _historico_cortado.set(True)
    if fixo > limite:
        raise ErroModelo("O texto ficou grande demais para o modelo. Seja mais específico.")
    return [
        {"role": "system", "content": instrucoes},
        *historico,
        {"role": "user", "content": pergunta},
    ]


def _ler_mensagens(resposta):
    """No streaming, o Ollama manda um JSON por linha, cada um com um pedaco."""
    for linha in resposta:
        parte = json.loads(linha)
        if "error" in parte:
            raise ErroModelo(f"O modelo parou no meio: {parte['error']}")
        if parte.get("done"):
            _anotar_uso(parte)
        yield parte["message"]


def _ler_aos_pedacos(resposta, ao_receber):
    pedacos = []
    for mensagem in _ler_mensagens(resposta):
        pedaco = mensagem["content"]
        if pedaco:
            ao_receber(pedaco)
            pedacos.append(pedaco)
    return "".join(pedacos).strip()
