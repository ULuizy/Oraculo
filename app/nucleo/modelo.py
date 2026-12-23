"""Tudo o que fala com a LLM fica aqui.

O Ollama fica "escutando" neste computador, no endereco abaixo (uma API).
"""

import http.client
import json
import urllib.error
import urllib.request
from contextlib import contextmanager
from functools import lru_cache

from app import config

MODELO = "gemma4:12b"  # para trocar de modelo, mude esta linha
ENDERECO = f"http://{config.ESTE_PC}:11434/api/chat"
ENDERECO_NA_MEMORIA = f"http://{config.ESTE_PC}:11434/api/ps"
ENDERECO_DA_FICHA = f"http://{config.ESTE_PC}:11434/api/show"
CONTEXTO = 8192  # quantos tokens o modelo considera de uma vez
MANTER_CARREGADO = "30m"  # sem uso, o modelo sai da memoria depois deste tempo
RESERVA_DA_RESPOSTA = 1500  # tokens do contexto deixados livres para o modelo escrever
TEXTO_SEM_PEDIDO = 80  # caracteres; passou disso, ele esta respondendo, nao pedindo ferramenta


ultimo_uso = (0, 0)  # (tokens lidos, tokens escritos) do ultimo pedido
historico_cortado = False  # alguma mensagem antiga deixou de caber?


class ErroModelo(Exception):
    """Nao deu para falar com o modelo. A mensagem diz o que verificar."""


def perguntar(instrucoes, pergunta, formato=None, ao_receber=None, historico=(),
              temperatura=0):
    """Envia um prompt ao modelo e devolve o texto da resposta.

    "historico" sao as mensagens anteriores da conversa.
    Com "ao_receber", o texto tambem e entregue aos pedacos (streaming).
    "temperatura" 0 e a resposta mais previsivel; acima disso, mais solta.
    """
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
    global ultimo_uso
    ultimo_uso = dados.get("prompt_eval_count", 0), dados.get("eval_count", 0)


def esta_carregado():
    """O modelo ja esta na memoria?"""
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


def _montar_mensagens(instrucoes, pergunta, historico):
    """Junta tudo, esquecendo as mensagens mais antigas se nao couber.

    1 token tem uns 3 caracteres. Melhor avisar do que deixar o Ollama cortar calado.
    """
    global historico_cortado
    fixo = len(instrucoes) + len(pergunta)
    limite = (CONTEXTO - RESERVA_DA_RESPOSTA) * 3
    while historico and fixo + sum(len(m["content"]) for m in historico) > limite:
        del historico[:2]  # a pergunta e a resposta mais antigas
        historico_cortado = True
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
