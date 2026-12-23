"""Monta a aplicacao: rotas, protecao, erros em portugues e os arquivos da tela."""

import mimetypes
import traceback
from http import HTTPStatus

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app import config
from app.api.protecao import Protecao, erro
from app.api.rotas import administracao, conta, conversa, empresa, ia
from app.nucleo import banco, usuarios

# o registro do Windows pode dizer que .js e texto comum, e o navegador recusaria
mimetypes.add_type("text/javascript", ".js")


def _erro_http(_, falha):
    nao_existe = falha.status_code == HTTPStatus.NOT_FOUND and falha.detail == "Not Found"
    return erro(falha.status_code, "Não existe." if nao_existe else falha.detail)


def _pedido_mal_formado(_, __):
    return erro(HTTPStatus.BAD_REQUEST, "Pedido mal formado.")


def _conta_recusada(_, motivo):
    return erro(HTTPStatus.BAD_REQUEST, str(motivo))


def _sem_banco(_, falha):
    traceback.print_exception(falha)
    return erro(HTTPStatus.SERVICE_UNAVAILABLE, "O Oráculo está sem o banco agora.")


def _pagina():
    return FileResponse(config.PASTA_DA_TELA / "index.html")


def criar():
    # sem /docs: o link do tunel e publico, e essa pagina baixa arquivos de fora
    aplicacao = FastAPI(title="Oráculo", docs_url=None, redoc_url=None, openapi_url=None)
    aplicacao.add_middleware(Protecao)
    aplicacao.add_exception_handler(HTTPException, _erro_http)
    aplicacao.add_exception_handler(RequestValidationError, _pedido_mal_formado)
    aplicacao.add_exception_handler(usuarios.ContaRecusada, _conta_recusada)
    aplicacao.add_exception_handler(banco.ErroBanco, _sem_banco)
    for assunto in (conta, conversa, ia, administracao, empresa):
        aplicacao.include_router(assunto.rotas, prefix="/api")
    # so a pagina e a pasta "assets" sao entregues: nenhum outro arquivo do PC e alcancavel
    for caminho in ("/", "/admin", "/empresa"):  # a pagina e publica; os dados, so com login
        aplicacao.get(caminho)(_pagina)
    aplicacao.mount("/assets", StaticFiles(directory=config.PASTA_DA_TELA / "assets", check_dir=False))
    return aplicacao
