"""Tudo o que fala com a LLM fica aqui.

O Ollama fica "escutando" neste computador, no endereco abaixo (uma API).
"""

import http.client
import json
import urllib.error
import urllib.request
from contextlib import contextmanager

from app import config

MODELO = "gemma4:12b"  # para trocar de modelo, mude esta linha
ENDERECO = f"http://{config.ESTE_PC}:11434/api/chat"
ENDERECO_NA_MEMORIA = f"http://{config.ESTE_PC}:11434/api/ps"
CONTEXTO = 8192  # quantos tokens o modelo considera de uma vez
MANTER_CARREGADO = "30m"  # sem uso, o modelo sai da memoria depois deste tempo
RESERVA_DA_RESPOSTA = 1500  # tokens do contexto deixados livres para o modelo escrever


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
    pedido = {
        "model": MODELO,
        "messages": _montar_mensagens(instrucoes, pergunta, list(historico)),
        "stream": ao_receber is not None,
        "think": False,  # sem "pensar em voz alta", para responder mais rapido
        "options": {"temperature": temperatura, "num_ctx": CONTEXTO},
        "keep_alive": MANTER_CARREGADO,  # recarregar o modelo custa segundos
    }
    if formato:
        pedido["format"] = formato  # obriga a resposta a seguir um formato JSON

    with _abrir(ENDERECO, pedido) as resposta:
        if ao_receber:
            return _ler_aos_pedacos(resposta, ao_receber)
        dados = json.load(resposta)
        _anotar_uso(dados)
        return dados["message"]["content"].strip()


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


def _ler_aos_pedacos(resposta, ao_receber):
    """No streaming, o Ollama manda um JSON por linha, cada um com um pedaco."""
    pedacos = []
    for linha in resposta:
        parte = json.loads(linha)
        if "error" in parte:
            raise ErroModelo(f"O modelo parou no meio: {parte['error']}")
        if parte.get("done"):
            _anotar_uso(parte)
        pedaco = parte["message"]["content"]
        if pedaco:
            ao_receber(pedaco)
            pedacos.append(pedaco)
    return "".join(pedacos).strip()
