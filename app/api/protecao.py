"""O que vale para todo pedido: cabecalhos de seguranca e recusa de corpo suspeito."""

from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders

MAXIMO_DO_CORPO = 16_000  # bytes
MAXIMO_COM_CERTIFICADO = 250_000  # o arquivo de autoridades de alguns provedores e grande
ROTAS_COM_CERTIFICADO = ("/api/empresa/banco/testar", "/api/empresa/banco/conectar")
CABECALHOS = {
    "Content-Security-Policy":
        "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
# o nome destes arquivos muda quando o conteudo muda: o navegador pode guardar
PASTA_QUE_PODE_GUARDAR = "/assets/"
SO_POR_HTTPS = "max-age=31536000"  # o navegador nunca mais abre este endereco sem cifra
GUARDAR = "public, max-age=31536000, immutable"


def veio_por_https(pedido):
    """Pelo tunel, que avisa neste cabecalho: ate aqui, o caminho e dentro do PC."""
    return pedido.headers.get("X-Forwarded-Proto") == "https"


def erro(status, mensagem):
    """Todo erro chega a tela neste formato."""
    return JSONResponse({"erro": mensagem}, status)


def _recusar(pedido):
    """A resposta de erro para um POST que nao deve ser lido, ou None."""
    # exigir JSON impede que um formulario de outro site mande pedidos
    if pedido.headers.get("Content-Type", "").partition(";")[0].strip() != "application/json":
        return erro(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Envie JSON.")
    tamanho = pedido.headers.get("Content-Length", "")
    if not tamanho.isdecimal():
        return erro(HTTPStatus.LENGTH_REQUIRED, "Pedido mal formado.")
    if int(tamanho) > (MAXIMO_COM_CERTIFICADO if pedido.url.path in ROTAS_COM_CERTIFICADO else MAXIMO_DO_CORPO):
        return erro(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Texto grande demais.")
    return None


class Protecao:
    """Camada em volta da aplicacao. E ASGI puro para nao segurar a resposta aos poucos."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def enviar(mensagem):
            if mensagem["type"] == "http.response.start":
                cabecalhos = MutableHeaders(scope=mensagem)
                cabecalhos.update(CABECALHOS)
                if veio_por_https(Request(scope)):
                    cabecalhos["Strict-Transport-Security"] = SO_POR_HTTPS
                if scope["path"].startswith(PASTA_QUE_PODE_GUARDAR) and mensagem["status"] == HTTPStatus.OK:
                    cabecalhos["Cache-Control"] = GUARDAR
            await send(mensagem)

        recusa = _recusar(Request(scope)) if scope["method"] == "POST" else None
        await (recusa or self.app)(scope, receive, enviar)
