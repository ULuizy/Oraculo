"""O que todo conector sabe fazer, e os erros que ele devolve.

Um conector fala com UM tipo de banco: abre a sessao cifrada e de leitura, conta o que existe la
dentro e roda uma consulta que o validador ja aprovou. Ele nao decide quem pode ver o que.
"""

from contextlib import contextmanager
from dataclasses import dataclass, field

LIMITE_DE_TEMPO = 15  # segundos por consulta
ESPERA_DA_CONEXAO = 8  # segundos


class ErroBanco(Exception):
    """O banco nao pode ser aberto. A mensagem diz o que verificar."""


class ErroDeConexao(ErroBanco):
    """O banco de uma empresa nao abriu. A mensagem pode ser mostrada a ela."""


class ErroDeConsulta(Exception):
    """A consulta foi recusada ou falhou. O motivo vai para o modelo, que tenta de outro jeito."""


@dataclass(frozen=True)
class Destino:
    host: str
    porta: int
    banco: str
    usuario: str
    senha: str = field(repr=False)  # para nunca sair num registro de erro
    certificado: str = ""  # a autoridade que assina o certificado do banco; vazio: as publicas


# (trechos da mensagem original, em minusculas) -> o que dizer. A primeira que servir vale
MOTIVOS = (
    (("certificate", "certificado", "hostname mismatch"),
     "Não consegui confirmar a identidade do banco: o certificado SSL dele não confere. Se o provedor usa "
     "certificado próprio, envie o arquivo dele (.pem ou .crt), e use o endereço exato que ele mostra."),
    (("no pg_hba",), "O banco não aceita este usuário vindo do Oráculo. Libere o IP do Oráculo no provedor."),
    (("ssl", "tls", "encryption"),
     "O banco não aceitou a conexão com SSL, que é obrigatória. Ative o SSL no provedor."),
    (("password", "authentication", "access denied", "login failed"),
     "O banco recusou a entrada. Confira usuário, senha e nome do banco, e se o IP do Oráculo está liberado."),
    (("does not exist", "unknown database", "cannot open database"),
     "Esse banco não existe no servidor. Confira o nome."),
)
SEM_RESPOSTA = "O banco não respondeu. Confira o endereço, a porta e se o IP do Oráculo está liberado no provedor."


def explicar(erro):
    """A falha da conexao em portugues. O texto original nao vai para a tela."""
    original = str(erro).lower()
    return next((mensagem for trechos, mensagem in MOTIVOS if any(t in original for t in trechos)), SEM_RESPOSTA)


class Conector:
    nome = ""  # o do banco, tambem no pedido ao modelo
    pelo_conector = False
    dialeto = ""  # o nome do SQL dele no sqlglot
    porta = 0
    banco_opcional = False
    falhas = ()  # os erros da biblioteca
    funcoes = frozenset()  # as que o validador deixa passar, alem das que o sqlglot conhece
    regras = ""  # o que muda no SQL, para o modelo

    @property
    def nome_na_tela(self):
        return f"{self.nome} (pelo Conector)" if self.pelo_conector else self.nome

    def _abrir(self, destino):
        """Uma conexao cifrada, com o certificado conferido, ja em modo de leitura."""
        raise NotImplementedError

    @contextmanager
    def sessao(self, destino):
        """Nada e gravado: ao sair, a conexao e fechada sem confirmar."""
        try:
            conexao = self._abrir(destino)
        except (*self.falhas, OSError) as erro:
            raise ErroDeConexao(explicar(erro)) from erro
        try:
            yield conexao
        except (*self.falhas, OSError) as erro:
            raise ErroDeConsulta(str(erro)) from erro
        finally:
            self._fechar(conexao)

    def _fechar(self, conexao):
        conexao.close()

    def buscar(self, conexao, sql, valores=()):
        """As linhas de uma consulta escrita por nos."""
        cursor = conexao.cursor()
        cursor.execute(sql, tuple(valores) or None)
        return cursor.fetchall()

    def consultar(self, conexao, sql, maximo):
        """(colunas, linhas) da consulta do modelo; o banco para no maximo de linhas."""
        raise NotImplementedError

    def cercar(self, selecao):
        """Obriga o banco a filtrar antes de tudo: sem isso, uma mensagem de erro da consulta
        poderia mostrar um valor de uma linha que a pessoa nao pode ver."""
        raise NotImplementedError

    def poderes(self, conexao):
        """O que este usuario do banco pode alem de ler, em texto. Vazio: so le."""
        raise NotImplementedError

    def schemas(self, conexao):
        """[(schema, quantas tabelas)] do que o usuario le."""
        raise NotImplementedError

    def colunas(self, conexao, schemas):
        """[(schema, tabela, coluna, tipo, le a coluna?)], na ordem do banco."""
        raise NotImplementedError

    def ligacoes(self, conexao, schemas):
        """[(schema, tabela, coluna, schema, tabela, coluna)]: chaves estrangeiras de uma coluna so."""
        raise NotImplementedError

    def indices(self, conexao, schemas):
        """[(schema, tabela, indice, coluna)] na ordem do indice, sem a chave primaria."""
        raise NotImplementedError


def lugares(valores):
    """"%s, %s" para um IN."""
    return ", ".join(["%s"] * len(valores))
