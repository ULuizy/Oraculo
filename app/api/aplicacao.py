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
from app.api import selo
from app.api.protecao import Protecao, erro
from app.api.rotas import administracao, banco, conta, conversa, empresa, ia, inteligencia
from app.nucleo import usuarios
from app.nucleo.conectores import ErroBanco, ErroDeConexao, ErroDeConsulta
from app.nucleo.memoria import TextoRecusado
from app.nucleo.modelo import ErroModelo
from app.nucleo.secoes import NaoExiste

# o registro do Windows pode dizer que .js e texto comum, e o navegador recusaria
mimetypes.add_type("text/javascript", ".js")


def _erro_http(_, falha):
    nao_existe = falha.status_code == HTTPStatus.NOT_FOUND and falha.detail == "Not Found"
    return erro(falha.status_code, "Não existe." if nao_existe else falha.detail)


def _pedido_mal_formado(_, falha):
    sem_selo = any(motivo["type"] == selo.RECUSADO for motivo in falha.errors())
    return erro(HTTPStatus.BAD_REQUEST, selo.AVISO if sem_selo else "Pedido mal formado.")


def _recusado(_, motivo):
    return erro(HTTPStatus.BAD_REQUEST, str(motivo))


def _nao_existe(_, motivo):
    return erro(HTTPStatus.NOT_FOUND, str(motivo))


def _sem_banco(_, falha):
    traceback.print_exception(falha)
    return erro(HTTPStatus.SERVICE_UNAVAILABLE, "O Oráculo está sem o banco agora.")


def _banco_da_empresa_falhou(_, falha):
    """A mensagem de conexao ja vem pronta; a da consulta e do banco, e so diz que nao deu."""
    pronta = isinstance(falha, ErroDeConexao)
    return erro(HTTPStatus.BAD_REQUEST, str(falha) if pronta else "O banco da empresa não respondeu como devia. Tente de novo.")


def _pagina(resto=""):  # o caminho dentro de /admin e assunto do Vue
    return FileResponse(config.PASTA_DA_TELA / "index.html")


def criar():
    # sem /docs: o link do tunel e publico, e essa pagina baixa arquivos de fora
    aplicacao = FastAPI(title="Oráculo", docs_url=None, redoc_url=None, openapi_url=None)
    aplicacao.add_middleware(Protecao)
    aplicacao.add_exception_handler(HTTPException, _erro_http)
    aplicacao.add_exception_handler(RequestValidationError, _pedido_mal_formado)
    aplicacao.add_exception_handler(usuarios.ContaRecusada, _recusado)
    aplicacao.add_exception_handler(TextoRecusado, _recusado)
    aplicacao.add_exception_handler(ErroModelo, _recusado)
    aplicacao.add_exception_handler(NaoExiste, _nao_existe)
    aplicacao.add_exception_handler(ErroBanco, _sem_banco)
    aplicacao.add_exception_handler(ErroDeConexao, _banco_da_empresa_falhou)
    aplicacao.add_exception_handler(ErroDeConsulta, _banco_da_empresa_falhou)
    for assunto in (conta, conversa, ia, administracao, empresa, banco, inteligencia):
        aplicacao.include_router(assunto.rotas, prefix="/api")
    # so a pagina e a pasta "assets" sao entregues: nenhum outro arquivo do PC e alcancavel
    for caminho in ("/", "/empresa", "/admin", "/admin/{resto:path}"):  # a pagina e publica; os dados, so com login
        aplicacao.get(caminho)(_pagina)
    aplicacao.mount("/assets", StaticFiles(directory=config.PASTA_DA_TELA / "assets", check_dir=False))
    return aplicacao
