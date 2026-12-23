"""Conector do Oraculo: roda ao lado do banco da empresa e deixa o Oraculo consultar por HTTPS.

Recebe {"sql", "maximo"} com a chave certa, roda UMA consulta em modo de leitura e devolve as linhas.
A senha do banco fica so aqui. Quem poe o HTTPS e o site da empresa (veja o LEIA-ME.md).
Os ajustes ficam no .env (veja exemplo.env), e o que muda de um banco para outro, em bancos.py.
"""

import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import bancos

PORTA = 8070
TAMANHO_DA_CHAVE = 32  # no minimo
MAIOR_PEDIDO = 200_000  # bytes
MAXIMO_DE_LINHAS = 100_001
MAIOR_RESPOSTA = 50_000_000  # bytes
AO_MESMO_TEMPO = 5  # consultas; as outras esperam a vez
ESPERA_DA_VEZ = 10  # segundos
OBRIGATORIOS = ("BANCO_HOST", "BANCO_USUARIO", "BANCO_SENHA")

_vez = threading.BoundedSemaphore(AO_MESMO_TEMPO)


class Recusado(Exception):
    """O que responder: o codigo HTTP e o motivo."""

    def __init__(self, status, erro, **outros):
        super().__init__(erro)
        self.status, self.corpo = status, {"erro": erro, **outros}


def tipo_do_banco():
    return os.environ.get("BANCO_TIPO", "").strip().lower()


def abrir_banco():
    return bancos.abrir(tipo_do_banco(), bancos.ler_ajustes(tipo_do_banco(), os.environ))


def consultar(sql, maximo):
    try:
        conexao = abrir_banco()
    except bancos.BancoFechado as erro:
        registrar(f"o banco nao abriu: {erro}")
        raise Recusado(503, "o banco não abriu") from erro
    try:
        colunas, linhas = bancos.consultar(tipo_do_banco(), conexao, sql, maximo)
        return {"tipo": tipo_do_banco(), "colunas": colunas, "linhas": _que_cabem(linhas)}
    except bancos.SqlRecusado as erro:
        raise Recusado(422, str(erro), codigo=erro.codigo, tipo=tipo_do_banco()) from erro
    finally:
        conexao.close()


def _que_cabem(linhas):
    """Todas as linhas, ou nenhuma: nunca uma parte sem avisar."""
    prontas, tamanho = [], 0
    for linha in linhas:
        prontas.append([bancos.para_json(valor) for valor in linha])
        tamanho += sum(len(str(valor)) for valor in prontas[-1])
        if tamanho > MAIOR_RESPOSTA:
            raise bancos.SqlRecusado("O resultado é grande demais. Peça menos colunas ou menos linhas.")
    return prontas


def _ler_pedido(corpo):
    try:
        pedido = json.loads(corpo)
        sql, maximo = pedido["sql"], pedido["maximo"]
    except (ValueError, KeyError, TypeError) as erro:
        raise Recusado(400, "pedido inválido") from erro
    if type(sql) is not str or type(maximo) is not int or not 1 <= maximo <= MAXIMO_DE_LINHAS or "\0" in sql:
        raise Recusado(400, "pedido inválido")
    return sql, maximo


def registrar(texto):
    print(time.strftime("%d/%m/%Y %H:%M:%S"), texto, flush=True)


class Porta(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # varias consultas na mesma ligacao
    server_version, sys_version = "ConectorDoOraculo", ""
    timeout = 60  # ligacao parada

    def do_GET(self):
        """Para conferir no navegador se o endereco chega aqui. Nao conta nada do banco."""
        self._responder(200, {"conector": "O Conector do Oráculo está ligado."})

    def do_POST(self):
        inicio = time.monotonic()
        try:
            resposta = self._atender()
        except Recusado as recusa:
            registrar(f"recusado ({recusa.status} {recusa.corpo.get('codigo', '')})")
            return self._responder(recusa.status, recusa.corpo)
        except Exception as erro:  # um pedido ruim nao derruba o conector
            registrar(f"falhou: {type(erro).__name__}")
            return self._responder(500, {"erro": "falha no conector"})
        registrar(f"respondido: {len(resposta['linhas'])} linhas em {time.monotonic() - inicio:.2f} s")
        self._responder(200, resposta)

    def _atender(self):
        tamanho = self.headers.get("Content-Length", "")
        if not (tamanho.isascii() and tamanho.isdecimal()) or int(tamanho) > MAIOR_PEDIDO:
            self.close_connection = True
            raise Recusado(413, "pedido grande demais")
        corpo = self.rfile.read(int(tamanho))  # antes de recusar: senao a resposta pode se perder
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {self.server.chave}".encode()):
            raise Recusado(401, "chave errada")
        sql, maximo = _ler_pedido(corpo)
        if not _vez.acquire(timeout=ESPERA_DA_VEZ):
            raise Recusado(503, "muitas consultas ao mesmo tempo")
        try:
            return consultar(sql, maximo)
        finally:
            _vez.release()

    def _responder(self, status, dados):
        corpo = json.dumps(dados, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):
        """O registro e o nosso: sem endereco, SQL nem dados."""


class Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):
        registrar(f"ligacao interrompida: {type(sys.exception()).__name__}")


def criar_servidor(onde, porta, chave):
    if len(chave) < TAMANHO_DA_CHAVE:
        sys.exit("Falta a CHAVE_DO_CONECTOR no .env. Copie a que a tela do Oráculo gerou.")
    servidor = Servidor((onde, porta), Porta)
    servidor.chave = chave
    return servidor


def conferir_ajustes():
    if faltam := [nome for nome in OBRIGATORIOS if not os.environ.get(nome, "").strip()]:
        sys.exit(f"Falta no .env: {', '.join(faltam)}")
    if tipo_do_banco() not in bancos.TIPOS:
        sys.exit(f"No .env, BANCO_TIPO precisa ser um destes: {', '.join(bancos.TIPOS)}")
    if not os.environ.get("BANCO_NOME", "").strip() and tipo_do_banco() != "mysql":  # nele, cada banco e um schema
        sys.exit("Falta no .env: BANCO_NOME")
    if not os.environ.get("BANCO_PORTA", "").strip().isdecimal() and os.environ.get("BANCO_PORTA", "").strip():
        sys.exit("No .env, BANCO_PORTA precisa ser um número.")


def main():
    conferir_ajustes()
    servidor = criar_servidor(os.environ.get("ESCUTAR", "127.0.0.1"), PORTA, os.environ.get("CHAVE_DO_CONECTOR", "").strip())
    try:
        abrir_banco().close()
        registrar("Conector ligado, e o banco abriu.")
    except bancos.BancoFechado as erro:
        registrar(f"Conector ligado, mas o banco nao abriu. Confira o .env: {erro}")
    servidor.serve_forever()


if __name__ == "__main__":
    main()
