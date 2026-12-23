"""Como o Conector abre e consulta cada tipo de banco. Aqui so se le.

Cada tipo tem "abrir" e "consultar". A consulta devolve (colunas, linhas), e coluna e (nome, tipo):
o PostgreSQL manda o texto e o numero do tipo; os outros mandam o valor pronto, sem numero.
"""

import ipaddress
import re
import socket
import ssl
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import NamedTuple

import certifi
import psycopg
import pymysql
import pytds
from psycopg import pq
from pymysql.cursors import SSCursor

ESPERA_DA_CONEXAO = 8  # segundos
LIMITE_DE_TEMPO = 15  # segundos por consulta


class BancoFechado(Exception):
    """O banco nao abriu. O motivo so vai para o registro: pode ter nomes da rede da empresa."""


class SqlRecusado(Exception):
    """O banco (ou uma trava daqui) recusou a consulta."""

    def __init__(self, motivo, codigo=""):
        super().__init__(motivo)
        self.codigo = codigo


class Ajustes(NamedTuple):
    """O que vem do .env."""

    host: str
    porta: int
    banco: str
    usuario: str
    senha: str
    ssl: bool
    certificado: str  # o arquivo com a autoridade do banco


def _conferir_rede(ajustes):
    """Sem SSL, so dentro do servidor ou da rede da empresa: a senha e os dados nao saem abertos na internet."""
    achados = socket.getaddrinfo(ajustes.host, ajustes.porta, type=socket.SOCK_STREAM)
    if not ajustes.ssl and any(ipaddress.ip_address(item[4][0].partition("%")[0]).is_global for item in achados):
        raise BancoFechado("esse banco esta na internet: ponha BANCO_SSL=sim no .env")


class PostgreSQL:
    porta = 5432
    falhas = (psycopg.Error,)
    comeco = (
        "BEGIN READ ONLY", f"SET LOCAL statement_timeout = '{LIMITE_DE_TEMPO}s'", "SET LOCAL search_path = public",
        "SET LOCAL standard_conforming_strings = on", "SET LOCAL timezone = 'America/Sao_Paulo'",
        "SET LOCAL datestyle = 'ISO'", "SET LOCAL intervalstyle = 'postgres'", "SET LOCAL bytea_output = 'hex'",
    )

    def abrir(self, ajustes):
        cifra = {"sslmode": "verify-full", "sslrootcert": ajustes.certificado} if ajustes.ssl else {"sslmode": "prefer"}
        return psycopg.connect(
            host=ajustes.host, port=ajustes.porta, dbname=ajustes.banco, user=ajustes.usuario, password=ajustes.senha,
            connect_timeout=ESPERA_DA_CONEXAO, application_name="oraculo-conector", client_encoding="utf8", autocommit=True, **cifra)

    def consultar(self, conexao, sql, maximo):
        for comando in self.comeco:
            self._rodar(conexao, comando)
        self._rodar(conexao, f"DECLARE oraculo NO SCROLL CURSOR FOR {sql}")  # so aceita leitura
        lido = self._rodar(conexao, f"FETCH FORWARD {maximo} FROM oraculo")
        colunas = [(lido.fname(numero).decode(), lido.ftype(numero)) for numero in range(lido.nfields)]
        return colunas, (tuple(self._texto(lido.get_value(linha, coluna)) for coluna in range(lido.nfields)) for linha in range(lido.ntuples))

    @staticmethod
    def _texto(valor):
        return None if valor is None else valor.decode()

    @staticmethod
    def _rodar(conexao, comando):
        """Pelo protocolo que so aceita um comando por vez: "SELECT 1; DELETE ..." e recusado pelo proprio banco."""
        resultado = conexao.pgconn.exec_params(comando.encode(), None)
        if resultado.status not in (pq.ExecStatus.COMMAND_OK, pq.ExecStatus.TUPLES_OK):
            codigo = resultado.error_field(pq.DiagnosticField.SQLSTATE) or b""
            raise SqlRecusado(pq.error_message(resultado), codigo.decode())
        return resultado


class MySQL:
    """MySQL e MariaDB. A sessao e de leitura, e a biblioteca so aceita um comando por vez."""

    porta = 3306
    falhas = (pymysql.Error,)
    comeco = re.compile(r"\s*\(*\s*(SELECT|WITH)\b|SHOW GRANTS\Z", re.IGNORECASE)
    # o mesmo da conexao direta: o texto entre aspas tem de ser lido como o Oraculo escreve
    modo = "ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION"

    def abrir(self, ajustes):
        conexao = pymysql.connect(
            host=ajustes.host, port=ajustes.porta, user=ajustes.usuario, password=ajustes.senha.encode(),
            ssl=ssl.create_default_context(cafile=ajustes.certificado) if ajustes.ssl else None, ssl_disabled=not ajustes.ssl,
            charset="utf8mb4", sql_mode=self.modo, local_infile=False, autocommit=False,
            connect_timeout=ESPERA_DA_CONEXAO, read_timeout=LIMITE_DE_TEMPO + 5, write_timeout=LIMITE_DE_TEMPO)
        limite = (f"max_statement_time = {LIMITE_DE_TEMPO}" if "mariadb" in conexao.get_server_info().lower()
                  else f"max_execution_time = {LIMITE_DE_TEMPO * 1000}")
        for ajuste in (limite, "time_zone = '-03:00'", "TRANSACTION READ ONLY"):
            conexao.cursor().execute(f"SET SESSION {ajuste}")
        conexao.begin()
        return conexao

    def consultar(self, conexao, sql, maximo):
        if not self.comeco.match(sql):
            raise SqlRecusado("O Conector so aceita SELECT.")
        conexao.cursor().execute(f"SET SESSION sql_select_limit = {maximo}")
        cursor = conexao.cursor(SSCursor)
        cursor.execute(sql)
        return [(coluna[0], None) for coluna in cursor.description or ()], cursor.fetchmany(maximo)


class SQLServer:
    """SQL Server e Azure SQL. Aqui nao existe sessao de leitura, e um pedido pode ter varios comandos: o texto e
    conferido antes, tudo e desfeito no fim, e o usuario do banco so deve ter SELECT."""

    porta = 1433
    falhas = (pytds.Error,)
    comeco = re.compile(r"\s*\(*\s*(SELECT|WITH)\b", re.IGNORECASE)
    entre_aspas = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|\[(?:[^\]]|\]\])*\]")
    # sobrou aspa, comentario ou ";" fora dos textos, ou uma palavra que so existe para comecar outro comando
    proibido = re.compile(
        r"['\"\[;]|--|/\*|(?<![\w@#$])(ADD|ALTER|BACKUP|BEGIN|BREAK|BULK|CHECKPOINT|CLOSE|COMMIT|CREATE|DBCC|DEALLOCATE|DECLARE|DELETE"
        r"|DENY|DROP|DUMP|EXEC|EXECUTE|GOTO|GRANT|IF|INSERT|INTO|KILL|LOAD|MERGE|OPEN|OPENDATASOURCE|OPENQUERY|OPENROWSET|PRINT"
        r"|RAISERROR|RECONFIGURE|RESTORE|RETURN|REVERT|REVOKE|ROLLBACK|SAVE|SET|SETUSER|SHUTDOWN|TRUNCATE|UPDATE|UPDATETEXT|USE"
        r"|WAITFOR|WHILE|WRITETEXT)(?![\w@#$])", re.IGNORECASE)

    def abrir(self, ajustes):
        conexao = pytds.connect(
            server=ajustes.host, port=ajustes.porta, database=ajustes.banco, user=ajustes.usuario, password=ajustes.senha,
            cafile=ajustes.certificado if ajustes.ssl else None, validate_host=True, enc_login_only=False,
            disable_connect_retry=True, pooling=False, autocommit=False, appname="oraculo-conector",
            timeout=LIMITE_DE_TEMPO, login_timeout=ESPERA_DA_CONEXAO)
        conexao.cursor().execute("SET QUOTED_IDENTIFIER ON; SET LOCK_TIMEOUT 5000")
        return conexao

    def consultar(self, conexao, sql, maximo):
        if not self.comeco.match(sql) or self.proibido.search(self.entre_aspas.sub(" ", sql)):
            raise SqlRecusado("O Conector so aceita um SELECT por vez.")
        cursor = conexao.cursor()
        cursor.execute(f"SET ROWCOUNT {maximo}")
        cursor.execute(sql)
        colunas, linhas = [(coluna[0], None) for coluna in cursor.description or ()], cursor.fetchmany(maximo)
        conexao.rollback()
        return colunas, linhas


TIPOS = {"postgresql": PostgreSQL(), "mysql": MySQL(), "sqlserver": SQLServer()}


def para_json(valor):
    """O que o JSON nao conhece vai com o nome do tipo, para chegar igual do outro lado."""
    match valor:
        case None | bool() | int() | float() | str():
            return valor
        case Decimal() | uuid.UUID():
            return {type(valor).__name__: str(valor)}
        case datetime() | date() | time():
            return {type(valor).__name__: valor.isoformat()}
        case timedelta():
            return {"timedelta": valor // timedelta(microseconds=1)}
        case bytes() | bytearray():
            return {"bytes": valor.hex()}
    return str(valor)


def ler_ajustes(tipo, ambiente):
    texto = {nome: ambiente.get(f"BANCO_{nome}", "").strip() for nome in ("HOST", "PORTA", "NOME", "USUARIO", "SSL", "CERTIFICADO")}
    return Ajustes(texto["HOST"], int(texto["PORTA"] or TIPOS[tipo].porta), texto["NOME"], texto["USUARIO"], ambiente.get("BANCO_SENHA", ""),
                   texto["SSL"].lower() == "sim", texto["CERTIFICADO"] or certifi.where())


def abrir(tipo, ajustes):
    banco = TIPOS[tipo]
    try:
        _conferir_rede(ajustes)
        return banco.abrir(ajustes)
    except (*banco.falhas, OSError) as erro:
        raise BancoFechado(str(erro)) from erro


def consultar(tipo, conexao, sql, maximo):
    banco = TIPOS[tipo]
    try:
        return banco.consultar(conexao, sql, maximo)
    except (*banco.falhas, OSError) as erro:
        raise SqlRecusado(str(erro)) from erro
