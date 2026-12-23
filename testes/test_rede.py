"""Para onde o Oraculo aceita conectar, e o que cada biblioteca faz quando falta o SSL."""

import socket
import threading
import unittest
from unittest import mock

import pytds

from app import config
from app.nucleo.conectores import TIPOS, Destino, ErroDeConexao, rede

INTERNOS = ("127.0.0.1", "127.9.9.9", "::1", "0.0.0.0", "::", "169.254.169.254", "fe80::1", "::ffff:127.0.0.1",
            "64:ff9b::7f00:1", "2002:7f00:1::", "224.0.0.1", "255.255.255.255")
DA_REDE_LOCAL = ("10.0.0.5", "192.168.1.1", "172.16.0.9", "fd00::1", "::ffff:192.168.0.1", "100.64.0.1")


class TestaRede(unittest.TestCase):
    def _env(self, **valores):
        troca = mock.patch.object(config, "ler_env", lambda: valores)
        troca.start()
        self.addCleanup(troca.stop)

    def test_so_enderecos_de_internet(self):
        self._env()
        for ip in INTERNOS + DA_REDE_LOCAL:
            with self.subTest(ip=ip):
                self.assertFalse(rede.pode_conectar(ip))
        for ip in ("8.8.8.8", "2606:4700:4700::1111"):
            self.assertTrue(rede.pode_conectar(ip))

    def test_a_rede_local_so_com_permissao_e_este_servidor_nunca(self):
        self._env(PERMITIR_REDE_LOCAL="sim")
        self.assertTrue(rede.pode_conectar("10.0.0.5"))
        for ip in INTERNOS:
            with self.subTest(ip=ip):
                self.assertFalse(rede.pode_conectar(ip))
        with mock.patch.object(socket, "getaddrinfo", lambda *_, **__: [(0, 0, 0, "", ("192.168.0.7", 0))]):
            self.assertFalse(rede.pode_conectar("192.168.0.7"))  # o proprio PC, pelo endereco da rede

    def test_um_nome_que_aponta_para_dentro_e_recusado(self):
        self._env()
        respostas = [(0, 0, 0, "", ("8.8.8.8", 0)), (0, 0, 0, "", ("127.0.0.1", 0))]
        with mock.patch.object(socket, "getaddrinfo", lambda *_, **__: respostas), self.assertRaisesRegex(ErroDeConexao, "interno"):
            rede.enderecos("esperto.com", 5432)

    def test_o_ip_fixo_vem_do_env(self):
        self._env(IP_DO_ORACULO="203.0.113.9")
        self.assertEqual(rede.ip_do_oraculo(), {"ip": "203.0.113.9", "fixo": True})


class TestaSemSSL(unittest.TestCase):
    """Um servidor de mentira que diz nao ter SSL: a senha nao pode sair daqui."""

    def _tentar(self, tipo, conversa):
        recebido = []
        servidor = socket.create_server((config.ESTE_PC, 0))
        self.addCleanup(servidor.close)

        def atender():
            cliente, _ = servidor.accept()
            with cliente:
                cliente.settimeout(3)
                try:
                    conversa(cliente, recebido)
                    recebido.append(cliente.recv(4096))
                except OSError:
                    pass

        linha = threading.Thread(target=atender, daemon=True)
        linha.start()
        destino = Destino("banco.teste", servidor.getsockname()[1], "b", "usuario", "senha-secreta")
        with mock.patch.object(rede, "enderecos", lambda *_: [config.ESTE_PC]), self.assertRaisesRegex(ErroDeConexao, "SSL, que é obrigatória"):
            with TIPOS[tipo].sessao(destino):
                pass
        linha.join(5)
        self.assertNotIn(b"usuario", b"".join(recebido))  # nem o pedido de entrada foi mandado

    def test_mysql(self):
        def conversa(cliente, _):
            capacidades = 0xFFFFFFFF & ~0x800  # tudo, menos SSL
            corpo = (b"\x0a8.0.0\0" + b"\1\0\0\0" + b"12345678\0" + (capacidades & 0xFFFF).to_bytes(2, "little") + b"\x21\2\0"
                     + (capacidades >> 16).to_bytes(2, "little") + b"\x15" + b"\0" * 10 + b"123456789012\0" + b"mysql_native_password\0")
            cliente.sendall(len(corpo).to_bytes(3, "little") + b"\0" + corpo)
        self._tentar("mysql", conversa)

    def test_sqlserver(self):
        def conversa(cliente, recebido):
            recebido.append(cliente.recv(4096))
            corpo = b"\0\0\x0b\0\6" + b"\1\0\x11\0\1" + b"\xff" + b"\x0f\0\0\0\0\0" + b"\2"  # 2: nao tenho cifra
            cliente.sendall(b"\4\1" + (len(corpo) + 8).to_bytes(2, "big") + b"\0\0\1\0" + corpo)
        self._tentar("sqlserver", conversa)

    def test_postgresql(self):
        def conversa(cliente, recebido):
            recebido.append(cliente.recv(4096))
            cliente.sendall(b"N")
        self._tentar("postgresql", conversa)

    def test_o_sqlserver_nao_manda_conectar_em_outro_lugar(self):
        desviado = pytds._TdsSocket.__new__(pytds._TdsSocket)
        with mock.patch.object(pytds._TdsSocket.__bases__[0], "login", lambda _: {"server": "127.0.0.1", "port": 5432}):
            with self.assertRaises(pytds.OperationalError):
                desviado.login()


if __name__ == "__main__":
    unittest.main()
