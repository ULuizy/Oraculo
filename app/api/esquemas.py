"""O que a tela pode mandar. Pedido fora destes formatos e recusado antes de chegar as rotas."""

from pydantic import BaseModel


class Entrada(BaseModel):
    nome: str = ""  # o e-mail (ou o nome, nas contas antigas)
    senha: str = ""


class Cadastro(Entrada):
    convite: str = ""


class TrocaDeSenha(BaseModel):
    atual: str = ""
    nova: str = ""


class Pergunta(BaseModel):
    pergunta: str = ""


class Conta(BaseModel):
    usuario: str = ""


class MudancaDeTexto(Conta):
    nome: str
    texto: str


class MudancaDeMemoria(Conta):
    acao: str
    id: int | None = None
    tipo: str = "fato"
    texto: str = ""


class MudancaDeConta(Conta):
    campo: str
    valor: str = ""


class ContaParaApagar(Conta):
    confirmacao: str = ""
