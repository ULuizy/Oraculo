"""O que a tela pode mandar. Pedido fora destes formatos e recusado antes de chegar as rotas."""

from pydantic import BaseModel, Field

from app.api.selo import Selada
from app.nucleo.conexoes import Pedido


class Entrada(BaseModel):
    nome: str = ""  # o e-mail (ou o nome, nas contas antigas)
    senha: Selada = ""


class CadastroComConvite(Entrada):
    convite: Selada


class CadastroDeEmpresa(Entrada):
    empresa: str


class TrocaDeSenha(BaseModel):
    atual: Selada = ""
    nova: Selada = ""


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


class ProvedorDaIA(BaseModel):
    provedor: str
    token: Selada = ""  # vazio: o que ja esta guardado


class ModeloDaIA(ProvedorDaIA):
    modelo: str


class BancoParaTestar(BaseModel):
    tipo: str
    host: str
    porta: int
    banco: str = ""
    usuario: str
    senha: Selada = ""  # vazia: a que ja esta guardada
    certificado: str = ""

    def pedido(self):
        return Pedido(**self.model_dump(include=set(Pedido._fields)))


class BancoParaConectar(BancoParaTestar):
    schemas: list[str]


# A administracao: em qual registro mexer vem no endereco; aqui, so o que muda


class Nomes(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)  # uma pagina


class Numeros(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=50)


class AcaoEmContas(Nomes):
    acao: str


class AcaoEmNumeros(Numeros):
    acao: str


class NomesParaApagar(Nomes):
    confirmacao: str


class NumerosParaApagar(Numeros):
    confirmacao: str


class ContaNova(BaseModel):
    email: str
    empresa: int


class ContaEditada(BaseModel):
    nome: str = ""
    email: str
    papel_empresa: bool
    ativa: bool


class SenhaDeOutro(BaseModel):
    nova: Selada = ""  # vazia: o Oraculo sorteia uma
    provisoria: bool = True  # so para as contas do chat


class EmpresaNova(BaseModel):
    nome: str


class EmpresaEditada(EmpresaNova):
    ativa: bool
    alma: str
    anotacoes: str = ""


class ConviteNovo(BaseModel):
    empresa: int


class MemoriaEditada(BaseModel):
    texto: str


class MemoriaNova(MemoriaEditada):
    conta: str
    tipo: str = "fato"
