"""Pelo Conector: um programa ao lado do banco da empresa (pasta conector/), chamado por HTTPS.

So o transporte muda: o SQL e as perguntas ao catalogo vem da classe de cada banco. Aqui, o "host" do
destino e o endereco inteiro (https://site/caminho) e a "senha" e a chave do Conector.
"""

import http.client
import json
import ssl
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import psycopg
from psycopg import adapt, pq, sql as textos
from pymysql.converters import escape_item

from app.nucleo.conectores import rede
from app.nucleo.conectores.base import LIMITE_DE_TEMPO, ErroDeConexao
from app.nucleo.conectores.mysql import MySQL
from app.nucleo.conectores.postgres import Postgres
from app.nucleo.conectores.sqlserver import SQLServer

PORTA = 443
HORARIO = ZoneInfo("America/Sao_Paulo")
FOLGA = 25  # segundos alem do limite da consulta: a vez na fila e a viagem
MAIOR_RESPOSTA = 80_000_000  # bytes
MAXIMO_DO_CATALOGO = 100_000  # linhas de uma consulta nossa (as colunas de todas as tabelas, por exemplo)
SEM_RESPOSTA = "O Conector não respondeu. Confira o endereço e se ele está ligado no servidor da empresa."
SEM_HTTPS = ("O certificado HTTPS desse site não confere. Use o endereço exato do site, com um certificado válido "
             "(o que abre no navegador sem aviso).")
OUTRO_BANCO = "O Conector respondeu, mas o banco dele é de outro tipo. Escolha na tela o mesmo que está em BANCO_TIPO, no .env dele."
RECUSAS = {
    401: "O Conector respondeu, mas a chave não confere. Ela precisa ser igual à CHAVE_DO_CONECTOR do .env dele.",
    500: "O Conector falhou ao consultar. Veja o registro dele no servidor da empresa.",
    502: "O site respondeu, mas o Conector está desligado. Ligue-o no servidor da empresa.",
}
# o que o Conector manda com o nome do tipo (para_json, em conector/bancos.py)
VOLTAR = {
    "Decimal": Decimal, "UUID": uuid.UUID, "datetime": datetime.fromisoformat, "date": date.fromisoformat, "time": time.fromisoformat,
    "timedelta": lambda total: timedelta(microseconds=total), "bytes": bytes.fromhex,
}


class _Ligacao(http.client.HTTPSConnection):
    """HTTPS ate um endereco ja conferido por rede.py. Nao segue redirecionamento."""

    def connect(self):
        cru = rede.abrir(self.host, self.port)
        cru.settimeout(LIMITE_DE_TEMPO + FOLGA)
        try:
            self.sock = self._context.wrap_socket(cru, server_hostname=self.host)
        except BaseException:
            cru.close()
            raise


class _Remota:
    """Faz as vezes da conexao com o banco: cada consulta e um pedido."""

    def __init__(self, destino):
        partes = urlsplit(destino.host)
        self.caminho = partes.path or "/"
        self.cabecalhos = {"Authorization": f"Bearer {destino.senha}", "Content-Type": "application/json", "User-Agent": "Oraculo"}
        self.ligacao = _Ligacao(partes.hostname, partes.port or PORTA, context=rede.contexto_ssl(""))
        self.ligacao.connect()

    def pedir(self, sql, maximo):
        """(codigo HTTP, resposta). A resposta e None se nao for a de um Conector."""
        try:
            self.ligacao.request("POST", self.caminho, json.dumps({"sql": sql, "maximo": maximo}), self.cabecalhos)
            resposta = self.ligacao.getresponse()
            corpo = resposta.read(MAIOR_RESPOSTA + 1)
        except (OSError, http.client.HTTPException) as erro:
            raise ErroDeConexao(SEM_RESPOSTA) from erro
        try:
            dados = json.loads(corpo) if len(corpo) <= MAIOR_RESPOSTA else None
        except ValueError:
            dados = None
        return resposta.status, dados if isinstance(dados, dict) else None


class _PeloConector:
    """Junta-se a classe do banco e troca so o caminho ate ele."""

    pelo_conector = True
    porta = PORTA
    tipo_la = ""  # o BANCO_TIPO dele

    def _abrir(self, destino):
        try:
            return _Remota(destino)
        except ssl.SSLError as erro:
            raise ErroDeConexao(SEM_HTTPS) from erro
        except OSError as erro:
            raise ErroDeConexao(SEM_RESPOSTA) from erro

    def _fechar(self, conexao):
        conexao.ligacao.close()

    def buscar(self, conexao, sql, valores=()):
        pronto = sql % tuple(map(self._escrever, valores)) if valores else sql
        _, linhas = self.consultar(conexao, pronto, MAXIMO_DO_CATALOGO + 1)
        if len(linhas) > MAXIMO_DO_CATALOGO:
            raise ErroDeConexao("Esse banco tem tabelas demais para o Conector. Libere menos tabelas para o usuário que só lê.")
        return linhas

    def consultar(self, conexao, sql, maximo):
        dados = self._conferir(*conexao.pedir(sql, maximo))
        leitores = [self._leitor(tipo) for _, tipo in dados["colunas"]]
        linhas = [tuple(None if valor is None else ler(valor) for ler, valor in zip(leitores, linha)) for linha in dados["linhas"]]
        return [nome for nome, _ in dados["colunas"]], linhas

    def _conferir(self, status, dados):
        # o primeiro Conector so tinha PostgreSQL e nao dizia o tipo
        if dados and status in (200, 422) and dados.get("tipo", "postgresql") != self.tipo_la:
            raise ErroDeConexao(OUTRO_BANCO)
        if dados and status == 200 and {"colunas", "linhas"} <= dados.keys():
            return dados
        if dados and status == 422 and "erro" in dados:
            raise self._erro_do_banco(str(dados["erro"]), str(dados.get("codigo")))
        if dados and status == 503 and "erro" in dados:
            raise ErroDeConexao(f"O Conector respondeu, mas {dados['erro']}. Veja o registro dele no servidor da empresa.")
        raise ErroDeConexao(RECUSAS.get(status, f"Esse endereço respondeu, mas não parece ser o Conector (código {status}). "
                                                "Confira o caminho criado no site."))

    def _escrever(self, valor):
        """O valor dentro do SQL, com as aspas do jeito desse banco."""
        raise NotImplementedError

    def _erro_do_banco(self, texto, _codigo):
        """O SQL falhou: um erro da mesma familia que a conexao direta daria."""
        return self.falhas[0](texto)

    def _leitor(self, _tipo):
        """Desfaz o para_json do Conector."""
        def ler(valor):
            if not isinstance(valor, dict):
                return valor
            ((nome, texto),) = valor.items()
            return VOLTAR[nome](texto)
        return ler


class PostgresPorConector(_PeloConector, Postgres):
    tipo_la = "postgresql"

    def _escrever(self, valor):
        return textos.Literal(valor).as_string()

    def _erro_do_banco(self, texto, codigo):
        try:
            return psycopg.errors.lookup(codigo)(texto)
        except KeyError:
            return psycopg.DatabaseError(texto)

    def _leitor(self, tipo):
        """O PostgreSQL manda tudo em texto, com o numero do tipo: quem le e a mesma biblioteca da conexao direta."""
        carregar = adapt.Transformer().get_loader(tipo, pq.Format.TEXT).load

        def ler(texto):
            valor = carregar(texto.encode())
            return valor.astimezone(HORARIO) if isinstance(valor, datetime) and valor.tzinfo else valor
        return ler


class MySQLPorConector(_PeloConector, MySQL):
    tipo_la = "mysql"

    def _escrever(self, valor):
        return escape_item(valor, "utf8mb4")


class SQLServerPorConector(_PeloConector, SQLServer):
    tipo_la = "sqlserver"

    def _escrever(self, valor):
        return "N'" + valor.replace("'", "''") + "'"
