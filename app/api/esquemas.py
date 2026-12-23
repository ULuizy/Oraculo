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


class Listagem(BaseModel):
    secao: str
    busca: str = Field("", max_length=200)
    filtros: dict[str, str] = {}
    ordem: str = ""  # o nome da coluna; "-" na frente: do maior para o menor
    pagina: int = Field(1, ge=1, le=1_000_000)


class Registro(BaseModel):
    secao: str
    id: str


class AcaoEmVarios(BaseModel):
    secao: str
    acao: str
    ids: list[str] = Field(min_length=1, max_length=50)  # uma pagina


class ContaNova(BaseModel):
    email: str
    empresa: int


class ContaEditada(Conta):
    nome: str = ""
    email: str
    papel_empresa: bool
    ativa: bool


class EmpresaEditada(BaseModel):
    id: int | None = None  # sem numero: empresa nova
    nome: str
    ativa: bool = True
    alma: str = ""
    anotacoes: str = ""


class ConviteNovo(BaseModel):
    empresa: int


class MemoriaEditada(BaseModel):
    id: int | None = None  # sem numero: memoria nova
    conta: str = ""
    tipo: str = "fato"
    texto: str
