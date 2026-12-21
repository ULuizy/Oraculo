"""O visual do chat no terminal.

Cada etapa gira enquanto roda (com os segundos passando) e depois vira um registro:

  ● funcao_chamada(...)                  verde se deu certo, vermelho se falhou
                                         (em tons apagados: a conversa e o principal)
    └ o que fez · detalhes · tempo
        1  o que ela produziu
"""

import os
import re
import shutil
import sys
import threading
import time

from app import config

# (olho, parte do nome ORÁCULO) em cada linha
LOGO = [
    (" ▄▀▀▀▄ ", "        ▄▀"),
    ("▐  ●  ▌", "█▀█ █▀█ ▄▀█ █▀▀ █ █ █   █▀█"),
    (" ▀▄▄▄▀ ", "█▄█ █▀▄ █▀█ █▄▄ █▄█ █▄▄ █▄█"),
]
LARGURA_DO_CARTAO = 44
QUADROS = "·•●•"
INTERVALO = 0.15  # segundos entre um desenho e outro
MAXIMO_DE_LINHAS_DO_DETALHE = 12

# cores no padrao ANSI, entendido pelo terminal do Windows
VIOLETA = "38;5;141"
TURQUESA = "38;5;80"
CINZA = "90"
# a conversa e o principal: branco forte
BRANCO = "97"
DESTAQUE = "1;97"
# os registros tecnicos ficam ao fundo: tons apagados
FUNDO = "38;5;241"
FUNDO_CLARO = "38;5;244"
FUNDO_VERDE = "38;5;65"
FUNDO_VERMELHO = "38;5;131"
FUNDO_VIOLETA = "38;5;97"

PALAVRAS_DO_SQL = re.compile(
    r"\b(SELECT|DISTINCT|FROM|WHERE|LEFT|INNER|JOIN|ON|GROUP|ORDER|BY|LIMIT|AND|OR|NOT"
    r"|AS|IN|IS|NULL|ILIKE|DESC|ASC|COUNT|SUM|AVG|MIN|MAX)\b"
)

if os.name == "nt":
    os.system("")  # liga as cores em janelas antigas do Windows


def pintar(texto, cor):
    """Colore o texto, so quando a saida e uma janela de verdade."""
    return f"\033[{cor}m{texto}\033[0m" if sys.stdout.isatty() else texto


def colorir_sql(linha):
    """Destaca de leve as palavras do SQL."""
    partes = PALAVRAS_DO_SQL.split(linha)  # as palavras ficam nas posicoes impares
    return "".join(
        pintar(parte, FUNDO_VIOLETA if i % 2 else FUNDO_CLARO) for i, parte in enumerate(partes)
    )


def mostrar_abertura(banco):
    """Mostra o cartao com o logo."""
    linhas = [
        [],
        *([(olho, VIOLETA), ("  ", CINZA), (nome, TURQUESA)] for olho, nome in LOGO),
        [],
        [("pergunte aos seus dados", VIOLETA)],
        [(f"banco {banco}  ·  somente leitura", CINZA)],
        [],
    ]
    borda = "─" * (LARGURA_DO_CARTAO + 6)
    lado = pintar("│", VIOLETA)
    print(pintar(f"╭{borda}╮", VIOLETA))
    for partes in linhas:
        conteudo = "".join(pintar(texto, cor) for texto, cor in partes)
        sobra = LARGURA_DO_CARTAO - sum(len(texto) for texto, _ in partes)
        print(f"{lado}   {conteudo}{' ' * sobra}   {lado}")
    print(pintar(f"╰{borda}╯", VIOLETA))
    print(pintar("  Roda do mouse ou PageUp rolam  ·  Ctrl+C interrompe", CINZA))
    print(pintar("  /alma e /memoria mostram quem ele é e o que lembra; /web pesquisa na internet", CINZA))


class TelaMuda:
    """Usada quando ninguem quer ver as etapas (testes e avaliacao)."""

    def passo(self, titulo, chamada):
        pass

    def concluir(self, info="", falhou=False):
        pass

    def detalhe(self, texto, sql=False, sempre=False):
        pass

    def escrever(self, pedaco):
        pass


class Tela:
    """Acompanha UMA pergunta. Crie uma nova a cada pergunta."""

    def __init__(self):
        self.inicio = time.time()
        self.respondendo = False
        self.atual = None  # (titulo, chamada, hora em que comecou)
        self.animacao = None
        self.parar = threading.Event()

    def passo(self, titulo, chamada):
        """Comeca uma etapa."""
        self.concluir()
        self.atual = titulo, chamada, time.time()
        if sys.stdout.isatty():  # so anima em uma janela de verdade
            self.parar.clear()
            self.animacao = threading.Thread(target=self._animar, daemon=True)
            self.animacao.start()

    def concluir(self, info="", falhou=False):
        """Troca o indicador girando pelo registro da etapa."""
        if not self.atual:
            return
        if self.animacao:
            self.parar.set()
            self.animacao.join()
            self.animacao = None
            print(f"\r{' ' * self._largura()}\r", end="")
        if not config.MOSTRAR_PASSOS:
            # modo quieto: some com o registro da etapa, fica so a resposta
            self.atual = None
            return
        titulo, chamada, comeco = self.atual
        resumo = " · ".join(filter(None, [titulo, info, f"{time.time() - comeco:.1f}s"]))
        marca = pintar("●", FUNDO_VERMELHO if falhou else FUNDO_VERDE)
        print(f"\n{marca} {pintar(chamada, FUNDO_CLARO)}")
        print(pintar(f"  └ {resumo}", FUNDO), flush=True)
        self.atual = None

    def detalhe(self, texto, sql=False, sempre=False):
        """Mostra o que a etapa produziu; SQL ganha numero de linha e cores.

        No modo quieto so aparecem o SQL e o que for marcado com "sempre".
        """
        self.concluir()
        if not (config.MOSTRAR_PASSOS or sql or sempre):
            return
        if not config.MOSTRAR_PASSOS:
            print()  # sem o registro da etapa, separa do que veio antes
        linhas = texto.splitlines()
        escondidas = len(linhas) - MAXIMO_DE_LINHAS_DO_DETALHE
        linhas = linhas[:MAXIMO_DE_LINHAS_DO_DETALHE]
        for numero, linha in enumerate(linhas, start=1):
            if sql:
                print(f"    {pintar(f'{numero:3}', FUNDO)}  {colorir_sql(linha)}")
            else:
                print(pintar(f"      {linha}", FUNDO))
        if escondidas > 0:
            print(pintar(f"      … (+{escondidas} linhas)", FUNDO))
        sys.stdout.flush()

    def escrever(self, pedaco):
        """Mostra um pedaco da resposta, mantendo o recuo."""
        if not self.respondendo:
            self.concluir()
            print(f"\n{pintar('♦', TURQUESA)} ", end="")
            self.respondendo = True
        # cada linha colorida por inteiro, para a cor nao se perder na quebra
        linhas = (pintar(linha, BRANCO) for linha in pedaco.split("\n"))
        print("\n  ".join(linhas), end="", flush=True)

    def encerrar(self, aviso=""):
        """Fecha a resposta e mostra um aviso, se houver."""
        self.concluir(falhou=bool(aviso))
        if self.respondendo:
            # termina a linha da resposta: a proxima animacao a apagaria
            print()
            if config.MOSTRAR_PASSOS:
                print(pintar(f"  {time.time() - self.inicio:.1f}s no total", FUNDO))
        if aviso:
            print(aviso)

    def _animar(self):
        _, chamada, comeco = self.atual
        quadro = 0
        while not self.parar.is_set():
            giro = QUADROS[quadro % len(QUADROS)]
            linha = f"{giro} {chamada}… ({time.time() - comeco:.0f}s · ctrl+c interrompe)"
            print(f"\r{pintar(linha[:self._largura()], FUNDO_VIOLETA)}", end="", flush=True)
            quadro += 1
            self.parar.wait(INTERVALO)

    @staticmethod
    def _largura():
        return shutil.get_terminal_size().columns - 1
