"""A janela do chat: a conversa rola em cima, a caixa de texto fica fixa embaixo.

Usa a biblioteca prompt_toolkit. A tela separada do terminal nao tem barra de
rolagem, por isso a conversa e guardada aqui e rolada pelo proprio programa.
Tudo o que o resto do codigo imprime com print() cai na conversa.
"""

import contextlib
import ctypes
import io
import re
import threading
import time
from functools import lru_cache

from prompt_toolkit.application import Application
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI, fragment_list_to_text, to_formatted_text
from prompt_toolkit.input.win32 import ConsoleInputReader, Win32Input
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.bindings.mouse import load_mouse_bindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import FormattedTextControl, HSplit, Layout, Window
from prompt_toolkit.layout.controls import UIContent, UIControl
from prompt_toolkit.layout.processors import AfterInput, ConditionalProcessor
from prompt_toolkit.mouse_events import MouseButton, MouseEventType
from prompt_toolkit.output.defaults import create_output
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import Frame, TextArea
from prompt_toolkit.widgets.base import Border

from app.terminal import area_de_transferencia, monitor
from app.terminal.tela import DESTAQUE, QUADROS, TURQUESA, pintar

INTERVALO_DE_DESENHO = 0.2  # segundos
LINHAS_POR_GIRO_DA_RODA = 3
# emojis e afins: a fonte do console nao sabe desenhar, apareceriam quebrados
SEM_DESENHO = re.compile("[\U00010000-\U0010ffff\u2700-\u27bf\u2b00-\u2bff\ufe0f\u200d]")

# modos do console do Windows
MOUSE, EDICAO_RAPIDA, OPCOES_ESTENDIDAS = 0x0010, 0x0040, 0x0080
GIRO_DA_RODA = (MouseEventType.SCROLL_UP.value, MouseEventType.SCROLL_DOWN.value)

# cantos arredondados na moldura
Border.TOP_LEFT, Border.TOP_RIGHT = "╭", "╮"
Border.BOTTOM_LEFT, Border.BOTTOM_RIGHT = "╰", "╯"

ESTILO = Style.from_dict({
    "frame.border": "#af87ff",
    "convite": "#5fd7d7 bold",
    "exemplo": "#767676 italic",
    monitor.PRONTO: "#87d787",
    monitor.INICIANDO: "#ffd75f",
    monitor.PARADO: "#8a8a8a",
    monitor.SEM_OLLAMA: "#ff5f5f",
    "info": "#767676",
})

AVISOS = {
    monitor.PRONTO: ("●", "pronto"),
    monitor.PARADO: ("○", "fora da memória (carrega na próxima pergunta)"),
    monitor.SEM_OLLAMA: ("×", "Ollama fechado"),
}


@lru_cache(maxsize=4096)
def quebrar(linha, largura):
    """Divide uma linha colorida em linhas da largura da janela, sem partir palavras."""
    letras = [(estilo, letra) for estilo, texto, *_ in to_formatted_text(ANSI(linha))
              for letra in texto]
    partes = []
    while True:
        ocupado, corte = 0, 0
        while corte < len(letras) and ocupado + get_cwidth(letras[corte][1]) <= largura:
            ocupado += get_cwidth(letras[corte][1])
            corte += 1
        if corte == len(letras):
            return (*partes, letras)
        if letras[corte][1] == " ":  # a palavra coube inteira
            fim, comeco = corte, corte + 1
        else:  # volta ate o ultimo espaco, se nao for perto demais do inicio
            espacos = [i for i in range(largura // 2, corte) if letras[i][1] == " "]
            fim = comeco = espacos[-1] + 1 if espacos else max(corte, 1)
        partes.append(letras[:fim])
        letras = letras[comeco:]


def _sem_cores(linha):
    return fragment_list_to_text(to_formatted_text(ANSI(linha)))


class Conversa(UIControl):
    """Guarda o que foi impresso e mostra o trecho que cabe na janela."""

    def __init__(self):
        self.linhas = [""]
        self.subida = 0  # quantas linhas a pessoa rolou para cima (0 = no fim)
        self.total = 0
        self.interromper = None  # a tarefa que deve parar na proxima escrita
        self.selecao = None  # arraste do mouse: ((linha, coluna), (linha, coluna))
        self.largura = 80  # da janela, no ultimo desenho
        self.primeira = 0  # qual linha da conversa esta no alto da janela

    # --- o suficiente para funcionar como saida do print()
    def isatty(self):
        return True

    def flush(self):
        pass

    def write(self, texto):
        if self.interromper is threading.current_thread():
            self.interromper = None
            raise KeyboardInterrupt
        for pedaco in re.split("([\r\n])", SEM_DESENHO.sub("", texto)):
            if pedaco == "\n":
                self.linhas.append("")
            elif pedaco == "\r":  # redesenha a linha atual (a animacao)
                self.linhas[-1] = ""
            else:
                self.linhas[-1] += pedaco
        return len(texto)

    # --- o desenho na janela
    def rolar(self, linhas):
        """Positivo sobe, negativo desce."""
        self.subida = max(0, self.subida + linhas)

    def create_content(self, width, height):
        todas = [parte for linha in self.linhas for parte in quebrar(linha, width)]
        if self.subida:  # texto novo nao tira do lugar quem esta lendo acima
            self.subida += max(0, len(todas) - self.total)
        self.total = len(todas)
        self.subida = min(self.subida, max(0, self.total - height))
        fim = self.total - self.subida
        self.largura, self.primeira = width, max(0, fim - height)
        visiveis = todas[self.primeira:fim]
        return UIContent(
            get_line=lambda i: self._marcar(visiveis[i], self.primeira + i),
            line_count=len(visiveis), show_cursor=False,
        )

    # --- marcar com o mouse, para copiar
    def mouse_handler(self, evento):
        if evento.button != MouseButton.LEFT:
            return
        ponto = (self.primeira + evento.position.y, evento.position.x)
        if evento.event_type == MouseEventType.MOUSE_DOWN:
            self.selecao = ponto, ponto
        elif evento.event_type == MouseEventType.MOUSE_MOVE and self.selecao:
            self.selecao = self.selecao[0], ponto

    def _marcado(self):
        """(comeco, fim) do que esta marcado; None para um clique sem arrastar."""
        if self.selecao and self.selecao[0] != self.selecao[1]:
            return sorted(self.selecao)
        return None

    def _marcar(self, letras, linha):
        """Inverte as cores das letras marcadas."""
        marcado = self._marcado()
        if not marcado or not marcado[0][0] <= linha <= marcado[1][0]:
            return letras
        (primeira, de), (ultima, ate) = marcado
        de = de if linha == primeira else 0
        ate = ate if linha == ultima else len(letras)
        return [
            (f"{estilo} reverse" if de <= coluna <= ate else estilo, letra)
            for coluna, (estilo, letra) in enumerate(letras)
        ]

    def selecionado(self):
        """O texto marcado, como foi escrito (sem as quebras feitas pela largura)."""
        marcado = self._marcado()
        if not marcado:
            return ""
        (linha1, de), (linha2, ate) = (self._no_texto(*ponto) for ponto in marcado)
        trecho = [_sem_cores(linha) for linha in self.linhas[linha1:linha2 + 1]]
        trecho[-1] = trecho[-1][:ate + 1]
        trecho[0] = trecho[0][de:]
        return "\n".join(trecho)

    def _no_texto(self, linha_na_janela, coluna):
        """Onde um ponto da janela fica no texto: (linha escrita, posicao nela)."""
        for numero, linha in enumerate(self.linhas):
            partes = quebrar(linha, self.largura)
            if linha_na_janela < len(partes):
                texto, fim = _sem_cores(linha), 0
                for parte in partes[:linha_na_janela + 1]:
                    pedaco = "".join(letra for _, letra in parte)
                    comeco = texto.find(pedaco, fim)
                    fim = comeco + len(pedaco)
                return numero, comeco + min(coluna, len(pedaco))
            linha_na_janela -= len(partes)
        return len(self.linhas) - 1, len(_sem_cores(self.linhas[-1]))


class ModoDoConsole:
    """Liga o mouse do console: a roda rola e o arraste marca texto."""

    def __init__(self):
        self.entrada = ctypes.windll.kernel32.GetStdHandle(-10)
        atual = ctypes.c_uint32()
        ctypes.windll.kernel32.GetConsoleMode(self.entrada, ctypes.byref(atual))
        self.original = atual.value

    def ligar_mouse(self):
        self._definir((self.original | MOUSE) & ~EDICAO_RAPIDA)

    def devolver(self):
        self._definir(self.original)

    def _definir(self, modo):
        ctypes.windll.kernel32.SetConsoleMode(self.entrada, modo | OPCOES_ESTENDIDAS)


def entrada_do_console():
    """O leitor classico do Windows, que recebe a roda do mouse direto do console."""
    entrada = Win32Input()
    entrada._use_virtual_terminal_input = False  # sem opcao publica para isso
    entrada.console_input_reader = ConsoleInputReader()
    return entrada


class Janela:
    def __init__(self, nome_modelo, situacao_do_modelo, preparar, responder):
        self.nome_modelo = nome_modelo
        self.monitor = situacao_do_modelo
        self.preparar = preparar  # roda uma vez, ao abrir
        self.responder = responder  # roda a cada pergunta
        self.conversa = Conversa()
        self.tarefa = None  # o que esta rodando em segundo plano

    def abrir(self):
        """Abre a janela e so volta quando a pessoa sair."""
        console = ModoDoConsole()
        app = self.montar(entrada_do_console(), create_output())
        try:
            console.ligar_mouse()
            with contextlib.redirect_stdout(self.conversa):
                app.run(pre_run=lambda: self.executar(self.preparar))
        finally:
            console.devolver()

    def executar(self, funcao, *argumentos):
        """Roda em segundo plano, para a janela continuar respondendo."""

        def rodar():
            try:
                funcao(*argumentos)
            except Exception as erro:  # o chat nao pode cair por uma pergunta
                print(f"\nErro inesperado: {erro!r}")
            except KeyboardInterrupt:
                print("\n(interrompido)")
            finally:
                self.tarefa = self.conversa.interromper = None

        self.tarefa = threading.Thread(target=rodar, daemon=True)
        self.tarefa.start()

    def montar(self, entrada=None, saida=None):
        """Conversa em cima; moldura com o campo de texto e a barra embaixo."""
        campo = TextArea(
            multiline=True,  # a caixa cresce; o Enter, abaixo, envia
            wrap_lines=True,
            dont_extend_height=True,
            prompt=[("class:convite", "› ")],
        )
        campo.control.input_processors.append(
            ConditionalProcessor(
                AfterInput("Pergunte qualquer coisa...", style="class:exemplo"),
                Condition(lambda: not campo.text),
            )
        )
        janela_da_conversa = Window(self.conversa)
        barra = Window(FormattedTextControl(self.barra), height=1)

        def pagina():
            informacao = janela_da_conversa.render_info
            return informacao.window_height - 1 if informacao else 10

        def enviar(evento):
            pergunta = campo.text.strip()
            if not pergunta or self.tarefa:  # uma resposta por vez
                return
            if pergunta.lower() == "sair":
                evento.app.exit()
                return
            campo.text = ""
            self.conversa.subida = 0
            self.conversa.selecao = None
            print("\n" + pintar("você › ", TURQUESA) + pintar(pergunta, DESTAQUE))
            self.executar(self.responder, pergunta)

        def copiar_ou_interromper(evento):
            """Com texto marcado, copia; sem nada marcado, interrompe a resposta."""
            marcado = (campo.buffer.copy_selection().text if campo.buffer.selection_state
                       else self.conversa.selecionado())
            self.conversa.selecao = None
            if marcado:
                try:
                    area_de_transferencia.copiar(marcado)
                except OSError as erro:
                    print(f"\n{erro}")
            elif self.tarefa:
                self.conversa.interromper = self.tarefa

        def colar(evento):
            try:
                texto = area_de_transferencia.ler()
            except OSError as erro:
                print(f"\n{erro}")
                return
            if campo.buffer.selection_state:  # colar por cima do que esta marcado
                campo.buffer.cut_selection()
            campo.buffer.insert_text(texto.replace("\r\n", "\n").replace("\r", "\n"))

        do_mouse = load_mouse_bindings().get_bindings_for_keys((Keys.WindowsMouseEvent,))[0]

        def mouse(evento):
            tipo = evento.data.split(";")[1]
            if tipo in GIRO_DA_RODA:
                sentido = 1 if tipo == MouseEventType.SCROLL_UP.value else -1
                self.conversa.rolar(sentido * LINHAS_POR_GIRO_DA_RODA)
                return None
            if tipo == MouseEventType.MOUSE_DOWN.value:  # so uma marcacao por vez
                campo.buffer.exit_selection()
                self.conversa.selecao = None
            return do_mouse.handler(evento)  # entrega a quem esta embaixo do ponteiro

        teclas = KeyBindings()
        teclas.add("enter")(enviar)
        # eager: a biblioteca tem um atalho "Ctrl+C e outra tecla", que atrasaria a copia
        teclas.add("c-c", eager=True)(copiar_ou_interromper)
        teclas.add("c-v")(colar)
        teclas.add("c-d")(lambda evento: evento.app.exit())
        teclas.add("pageup")(lambda evento: self.conversa.rolar(pagina()))
        teclas.add("pagedown")(lambda evento: self.conversa.rolar(-pagina()))
        teclas.add(Keys.WindowsMouseEvent)(mouse)

        return Application(
            layout=Layout(HSplit([janela_da_conversa, Frame(campo), barra]), campo),
            key_bindings=teclas,
            style=ESTILO,
            full_screen=True,  # tela separada; ao sair, o terminal volta como estava
            refresh_interval=INTERVALO_DE_DESENHO,
            input=entrada,
            output=saida,
        )

    def barra(self):
        """Situacao do modelo e o que da para fazer agora."""
        situacao = self.monitor.situacao
        if situacao == monitor.INICIANDO:
            giro = QUADROS[int(time.time() / INTERVALO_DE_DESENHO) % len(QUADROS)]
            icone, texto = giro, f"iniciando o modelo... {time.time() - self.monitor.desde:.0f}s"
        else:
            icone, texto = AVISOS[situacao]

        if self.conversa.interromper:
            dica = "interrompendo..."
        elif self.conversa.subida:
            dica = "lendo acima · PageDown desce"
        else:
            dica = f"{self.nome_modelo}  ·  Ctrl+C copia  ·  Ctrl+V cola  ·  sair para fechar"
        return [
            (f"class:{situacao}", f" {icone} {texto}"),
            ("class:info", f"  ·  {dica}"),
        ]
