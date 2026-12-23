"""Pagina Empresa, aba Banco de dados: a empresa conecta o banco dela.

So a conta Empresa, e so a propria: o numero da empresa nunca vem do pedido. A senha entra, mas
nunca sai em resposta nenhuma.
"""

import io
import zipfile

from fastapi import APIRouter, Response

from app import config
from app.api import sessoes
from app.api.esquemas import BancoParaConectar, BancoParaTestar
from app.api.sessoes import SessaoDoGestor
from app.nucleo import armazem, conexoes, empresas
from app.nucleo.conectores import rede

rotas = APIRouter(prefix="/empresa/banco")
ARQUIVOS_DO_CONECTOR = ("LEIA-ME.md", "conector.py", "bancos.py", "requirements.txt", "Dockerfile", "docker-compose.exemplo.yml", "exemplo.env")


def _situacao():
    return {"conexao": conexoes.resumo(empresas.atual().id), "tipos": conexoes.tipos()}


@rotas.post("")
def ver(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return _situacao()


@rotas.post("/ip")
def ver_ip(sessao: SessaoDoGestor):
    """O IP que a empresa libera no provedor. So quando ela pede: a resposta vem de fora."""
    return rede.ip_do_oraculo()


@rotas.get("/conector.zip")
def baixar_conector(sessao: SessaoDoGestor):
    """O programa que a empresa instala ao lado do banco dela. Sem chave nem senha dentro."""
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_DEFLATED) as arquivos:
        for nome in ARQUIVOS_DO_CONECTOR:
            # vai para um Linux: sem as quebras de linha do Windows, que estragam o .env
            texto = (config.RAIZ / "conector" / nome).read_text(encoding="utf-8")
            arquivos.writestr(f"oraculo-conector/{nome}", texto.encode())
    return Response(pacote.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="oraculo-conector.zip"'})


@rotas.post("/testar")
def testar(corpo: BancoParaTestar, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        return conexoes.testar(corpo.pedido())


@rotas.post("/conectar")
def conectar(corpo: BancoParaConectar, sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        trocou = conexoes.conectar(corpo.pedido(), corpo.schemas)
        sessoes.recomecar_conversas_de(conexoes.contas_da_empresa())
        return {**_situacao(), "acessos_recomecaram": trocou}


@rotas.post("/desconectar")
def desconectar(sessao: SessaoDoGestor):
    with armazem.como(sessao.usuario):
        conexoes.desconectar()
        sessoes.recomecar_conversas_de(conexoes.contas_da_empresa())
        return _situacao()
