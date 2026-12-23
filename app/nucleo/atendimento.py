"""Atende uma pergunta, no terminal ou na web, dizendo antes de quem sao os dados.

E a unica porta para o chat.responder: quem fala so le o que o Acesso dele permite.
"""

from app.nucleo import banco, chat, empresas


def responder(pergunta, tela, historico=()):
    """Como chat.responder, com o acesso de quem fala."""
    with banco.usar(empresas.acesso()):
        return chat.responder(pergunta, tela, historico)
