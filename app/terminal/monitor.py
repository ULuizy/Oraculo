"""Acompanha, em segundo plano, se o modelo esta na memoria.

Assim a caixa de texto mostra a situacao sem travar a digitacao.
"""

import threading
import time

from app.nucleo import modelo

INICIANDO = "iniciando"
PRONTO = "pronto"
PARADO = "parado"  # o Ollama responde, mas o modelo nao esta na memoria
SEM_OLLAMA = "sem-ollama"
INTERVALO = 2  # segundos entre uma verificacao e outra


class Monitor:
    def __init__(self):
        self.situacao = INICIANDO
        self.desde = time.time()

    def iniciar(self):
        """Carrega o modelo e passa a vigiar, sem bloquear o chat."""
        threading.Thread(target=self._acompanhar, daemon=True).start()

    def atualizar(self):
        try:
            self.situacao = PRONTO if modelo.esta_carregado() else PARADO
        except modelo.ErroModelo:
            self.situacao = SEM_OLLAMA

    def _acompanhar(self):
        try:
            modelo.carregar()
        except modelo.ErroModelo:
            pass  # a verificacao abaixo mostra o problema na caixa
        while True:
            self.atualizar()
            time.sleep(INTERVALO)
