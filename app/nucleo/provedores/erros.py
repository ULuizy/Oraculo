"""As falhas dos provedores, em portugues e dizendo o que fazer.

Cada biblioteca tem os seus erros, mas todas dizem o codigo HTTP: e por ele que se decide. O texto do provedor
nunca vai para a tela, porque pode trazer um pedaco do token.
"""

from contextlib import contextmanager

QUEM_CONFERE = "A conta Empresa confere isso na página Empresa, em Inteligência artificial."
SEM_CREDITO = ("credit balance", "insufficient_quota", "insufficient balance", "insufficient credits", "available credits")


class ErroModelo(Exception):
    """Nao deu para falar com o modelo. A mensagem diz o que verificar."""


def _codigo(erro):
    codigo = getattr(erro, "status_code", None) or getattr(erro, "code", None)
    return codigo if isinstance(codigo, int) else None


def _motivo(erro, nome):
    codigo = _codigo(erro)
    texto = f"{erro} {getattr(erro, 'body', '')}".lower()  # a biblioteca da OpenAI nem sempre poe o motivo na mensagem
    if codigo == 402 or any(sinal in texto for sinal in SEM_CREDITO):
        return f"Acabaram os créditos da empresa em {nome}. É preciso pôr mais no site do provedor."
    if codigo == 400 and "not scoped to a workspace" in texto:  # so a Anthropic tem isso; o token em si esta certo
        return (f"Este token de {nome} vale para a organização inteira, e o Oráculo precisa de um que valha para um workspace. "
                "Crie outro na página do provedor, escolhendo um workspace em \"Scope\".")
    if codigo == 401 or (codigo == 400 and "api key" in texto):  # o Grok e o Gemini respondem 400
        return f"{nome} recusou o token: ele pode estar incompleto, vencido, desativado ou apagado. {QUEM_CONFERE}"
    if codigo == 403:
        return f"{nome} não autorizou o pedido: o token não tem permissão para este modelo ou chegou ao limite de gasto. {QUEM_CONFERE}"
    if codigo == 404:
        return f"Este modelo não existe mais em {nome}, ou não está disponível para este token. {QUEM_CONFERE}"
    if codigo == 429:
        return f"Muitos pedidos seguidos para {nome}, ou acabou a cota do token. Espere um pouco e tente de novo."
    if codigo:
        return f"{nome} não conseguiu responder (erro {codigo}). Tente de novo; se continuar, escolha outro modelo."
    return f"Não consegui falar com {nome}. Tente de novo."


@contextmanager
def traduzir_erros(nome, *da_biblioteca):
    """Dentro deste bloco, falha da biblioteca ou da rede vira ErroModelo."""
    import httpx2  # a rede de todas as bibliotecas daqui

    try:
        yield
    except (*da_biblioteca, httpx2.HTTPError) as erro:
        raise ErroModelo(_motivo(erro, nome)) from None
