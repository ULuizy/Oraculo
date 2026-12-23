"""O painel Nucleo: a alma e a memoria da empresa de quem entrou, e o que o Oraculo aprendeu com a pessoa.

So leitura, e sempre de quem entrou: todos da empresa veem o nucleo dela e o de nenhuma outra. Quem
muda e o administrador, na pagina dele (administracao.py).
"""

from fastapi import APIRouter

from app.api.sessoes import SessaoAtual
from app.nucleo import armazem, memoria

rotas = APIRouter(prefix="/ia")


@rotas.post("")
def ver(sessao: SessaoAtual):
    with armazem.como(sessao.usuario):
        return {**memoria.retrato(), "usuario": sessao.usuario}
