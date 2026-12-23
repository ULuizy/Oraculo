"""Um PostgreSQL so para os testes, com SSL e certificado proprios, apagado no fim.

Nada aqui toca no banco de verdade do Oraculo: a porta, a pasta e as senhas sao trocadas enquanto
a classe de teste roda. Cada processo tem o seu, entao os arquivos de teste rodam em paralelo.
"""

import atexit
import datetime
import shutil
import socket
import subprocess
import tempfile
from functools import cache
from pathlib import Path
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import config
from app.nucleo import armazem, cofre
from app.nucleo.conectores import Destino, rede
from scripts import preparar_banco

HOST = "banco.teste"  # o nome escrito no certificado
LEITOR, VARIAVEL, SENHA_DO_LEITOR = "leitor_de_teste", "PG_SENHA_DE_TESTE", "senha-do-leitor"
ENV = {"PG_SENHA_ADMIN": "senha-do-admin", armazem.SENHA: "senha-do-app", VARIAVEL: SENHA_DO_LEITOR,
       cofre.CHAVE: "A" * 43}


def criar_certificado(nome):
    """(certificado, chave), em PEM: ele mesmo e a autoridade."""
    chave = ec.generate_private_key(ec.SECP256R1())
    quem = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nome)])
    agora = datetime.datetime.now(datetime.UTC)
    certificado = (
        x509.CertificateBuilder().subject_name(quem).issuer_name(quem).public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1)).not_valid_after(agora + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(nome)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(chave, hashes.SHA256()))
    return (certificado.public_bytes(serialization.Encoding.PEM).decode(),
            chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode())


@cache
def _ligar():
    """(porta, pasta, certificado). Uma vez por processo: criar o cluster leva alguns segundos."""
    raiz = Path(tempfile.mkdtemp(prefix="oraculo_teste_"))
    pasta = raiz / "pg"
    with socket.socket() as livre:
        livre.bind((config.ESTE_PC, 0))
        porta = livre.getsockname()[1]
    with mock.patch.object(config, "ler_env", lambda: ENV):
        preparar_banco.criar_cluster(pasta)
    certificado, chave = criar_certificado(HOST)
    (pasta / "server.crt").write_text(certificado)
    (pasta / "server.key").write_text(chave)
    with (pasta / "postgresql.conf").open("a") as ajustes:
        ajustes.write(f"\nport = {porta}\nlisten_addresses = '{config.ESTE_PC}'\nssl = on\nfsync = off\n")
    pg_ctl = [config.PG_BIN / "pg_ctl", "-D", pasta, "-w"]

    def desligar():
        subprocess.run([*pg_ctl, "-m", "immediate", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(raiz, ignore_errors=True)

    atexit.register(desligar)
    subprocess.run([*pg_ctl, "-l", raiz / "pg.log", "start"], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return porta, pasta, certificado


def trocas():
    """O que muda enquanto o PostgreSQL temporario faz o papel do banco do Oraculo e o das empresas."""
    porta, pasta, _ = _ligar()
    return [
        mock.patch.object(config, "PG_PORTA", porta), mock.patch.object(config, "PG_CLUSTER", pasta),
        mock.patch.object(config, "ler_env", lambda: ENV),
        mock.patch.object(rede, "enderecos", lambda host, porta: [config.ESTE_PC]),
        mock.patch.object(rede, "PASTA_DOS_CERTIFICADOS", pasta.parent / "certificados"),
    ]


def usar(classe):
    """Chame no setUpClass."""
    for troca in trocas():
        troca.start()
        classe.addClassCleanup(troca.stop)
    classe.addClassCleanup(armazem.fechar_conexoes)
    preparar_banco.criar_usuario(LEITOR, VARIAVEL)


def certificado():
    return _ligar()[2]


def destino(banco, **outros):
    campos = {"host": HOST, "porta": config.PG_PORTA, "usuario": LEITOR, "senha": SENHA_DO_LEITOR,
              "certificado": certificado(), **outros}
    return Destino(banco=banco, **campos)
