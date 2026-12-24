"""O que toda IA da nuvem tem em comum.

As bibliotecas dos provedores so sao importadas no primeiro uso: abrir o programa nao espera por elas.
"""

from abc import ABC, abstractmethod
from typing import NamedTuple

MAXIMO_DA_RESPOSTA = 16000  # tokens, contando o que o modelo pensa antes de escrever
ESPERA = 300  # segundos sem novidade


class Modelo(NamedTuple):
    id: str
    nome: str


class Resposta(NamedTuple):
    texto: str
    lidos: int  # tokens
    escritos: int
    cortada: bool = False  # chegou ao limite antes do fim
    ferramentas: tuple = ()  # os nomes das que o modelo pediu


class Provedor(ABC):
    """Nada fica guardado aqui: o token chega a cada pedido e vai embora com ele."""

    tipo = ""  # como fica no banco
    nome = ""  # como aparece na tela
    apelido = ""  # nas mensagens: "O Claude se recusou..."
    onde_criar = ""  # a pagina onde a empresa cria o token
    endereco = ""
    cuidado = ""  # o que a empresa precisa saber deste provedor antes de criar o token e mandar dados para ele
    nao_servem = {}  # {comeco do token: por que esse tipo de token nao serve}

    @classmethod
    @abstractmethod
    def listar(cls, token):
        """Os Modelos que este token alcanca e que servem para o Oraculo (JSON e ferramentas)."""

    @classmethod
    @abstractmethod
    def pedir(cls, token, modelo, instrucoes, mensagens, formato=None, ferramentas=None, ao_receber=None):
        """Faz um pedido e devolve a Resposta. O texto tambem vai aos pedacos para "ao_receber".

        "formato" e um esquema JSON; "ferramentas", {nome: para que serve}. O chat nunca usa os dois juntos.
        """


def comecar_pela_pessoa(instrucoes, mensagens):
    """O Oraculo abre a conversa com uma saudacao, e ha provedores que exigem que a pessoa fale primeiro."""
    while mensagens[0]["role"] == "assistant":
        instrucoes += f"\n\nVocê abriu a conversa dizendo: {mensagens[0]['content']}"
        mensagens = mensagens[1:]
    return instrucoes, mensagens
