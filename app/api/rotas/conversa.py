"""Perguntar e receber a resposta aos poucos."""

from http import HTTPStatus

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.esquemas import Pergunta
from app.api.sessoes import SessaoAtual
from app.api.transmissao import transmitir

MAXIMO_DA_PERGUNTA = 2000  # caracteres

rotas = APIRouter()


@rotas.post("/perguntar")
def perguntar(corpo: Pergunta, sessao: SessaoAtual):
    pergunta = corpo.pergunta.strip()
    if not 0 < len(pergunta) <= MAXIMO_DA_PERGUNTA:
        raise HTTPException(HTTPStatus.BAD_REQUEST,
                            f"Escreva até {MAXIMO_DA_PERGUNTA} caracteres.")
    # uma linha JSON por evento, enviada na hora; o cabecalho pede para ninguem segurar
    return StreamingResponse(transmitir(sessao, pergunta), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})
