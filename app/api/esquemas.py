"""O que a tela pode mandar. Pedido fora destes formatos e recusado antes de chegar as rotas."""

from pydantic import BaseModel, Field

from app.nucleo.conexoes import Pedido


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


class Chave(Conta):
    """Ligar ou desligar algo de uma conta (ter o papel Empresa, estar ativa)."""

    ligar: bool


class FiltroDaPessoa(BaseModel):
    nome: str
    valores: list[str] = []
    regras: dict[str, str | None]  # {tabela ou "*": coluna}; coluna vazia: a tabela fica livre do filtro


class Alcance(BaseModel):
    filtros: list[FiltroDaPessoa]


class MudancaDeAcesso(Conta):
    ve_tudo: bool
    filtros: list[FiltroDaPessoa] = []


class BancoParaTestar(BaseModel):
    tipo: str
    host: str
    porta: int
    banco: str = ""
    usuario: str
    senha: str = Field("", repr=False)  # vazia: a que ja esta guardada
    certificado: str = ""

    def pedido(self):
        return Pedido(**self.model_dump(include=set(Pedido._fields)))


class BancoParaConectar(BancoParaTestar):
    schemas: list[str]
