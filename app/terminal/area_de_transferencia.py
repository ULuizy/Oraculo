"""O Ctrl+C e o Ctrl+V: le e escreve texto na area de transferencia do Windows."""

import ctypes
import time
from contextlib import contextmanager
from ctypes import wintypes

TEXTO_UNICODE = 13
MEMORIA_MOVIVEL = 0x0002
TENTATIVAS = 10  # outro programa pode estar usando por um instante

_janelas = ctypes.WinDLL("user32")
_nucleo = ctypes.WinDLL("kernel32")
# sem declarar os tipos, o Python corta os enderecos em um Windows de 64 bits
for _funcao, _resultado, _argumentos in (
    (_janelas.OpenClipboard, wintypes.BOOL, [wintypes.HWND]),
    (_janelas.GetClipboardData, wintypes.HANDLE, [wintypes.UINT]),
    (_janelas.SetClipboardData, wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE]),
    (_nucleo.GetConsoleWindow, wintypes.HWND, []),
    (_nucleo.GlobalAlloc, wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t]),
    (_nucleo.GlobalLock, wintypes.LPVOID, [wintypes.HGLOBAL]),
    (_nucleo.GlobalUnlock, wintypes.BOOL, [wintypes.HGLOBAL]),
):
    _funcao.restype, _funcao.argtypes = _resultado, _argumentos


@contextmanager
def _aberta():
    for _ in range(TENTATIVAS):
        if _janelas.OpenClipboard(_nucleo.GetConsoleWindow()):
            break
        time.sleep(0.02)
    else:
        raise OSError("Outro programa está usando a área de transferência. Tente de novo.")
    try:
        yield
    finally:
        _janelas.CloseClipboard()


def ler():
    """O texto copiado. Vazio se o que foi copiado nao for texto."""
    with _aberta():
        bloco = _janelas.GetClipboardData(TEXTO_UNICODE)
        if not bloco:
            return ""
        try:
            return ctypes.wstring_at(_nucleo.GlobalLock(bloco))
        finally:
            _nucleo.GlobalUnlock(bloco)


def copiar(texto):
    dados = ctypes.create_unicode_buffer(texto)
    with _aberta():
        _janelas.EmptyClipboard()
        # depois do SetClipboardData, a memoria passa a ser do Windows
        bloco = _nucleo.GlobalAlloc(MEMORIA_MOVIVEL, ctypes.sizeof(dados))
        ctypes.memmove(_nucleo.GlobalLock(bloco), dados, ctypes.sizeof(dados))
        _nucleo.GlobalUnlock(bloco)
        if not _janelas.SetClipboardData(TEXTO_UNICODE, bloco):
            raise OSError("Não consegui copiar o texto. Tente de novo.")
