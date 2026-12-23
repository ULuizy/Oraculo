"""Para onde o Oraculo pode abrir conexao, e em qual certificado ele confia.

O endereco vem da tela, e a tela tem link publico: sem esta conferencia, alguem usaria o Oraculo
para alcancar o que so ele enxerga (o proprio banco, o roteador, a rede da empresa).
"""

import hashlib
import ipaddress
import socket
import ssl
import urllib.request

import certifi

from app import config
from app.nucleo.conectores.base import ESPERA_DA_CONEXAO, SEM_RESPOSTA, ErroDeConexao

PERMITIR_REDE_LOCAL = "PERMITIR_REDE_LOCAL"  # no .env, "sim": o Oraculo roda dentro da empresa
IP_DO_ORACULO = "IP_DO_ORACULO"  # no .env, quando o servidor tem IP fixo
QUEM_DIZ_O_IP = "https://checkip.amazonaws.com"
PASTA_DOS_CERTIFICADOS = config.RAIZ / "dados" / "certificados"
ENDERECO_INTERNO = ("Esse endereço é interno, e o Oráculo só conecta em bancos com endereço de internet. Se ele "
                    f"roda dentro da empresa, quem cuida do servidor pode pôr {PERMITIR_REDE_LOCAL}=sim no .env.")
NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _de_verdade(texto):
    """O endereco final: um IPv4 pode vir escondido dentro de um IPv6."""
    ip = ipaddress.ip_address(texto.partition("%")[0])
    if ip.version == 4:
        return ip
    if ip in NAT64:
        return ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.ipv4_mapped or ip.sixtofour or ip


def _deste_servidor():
    try:
        return {_de_verdade(item[4][0]) for item in socket.getaddrinfo(socket.gethostname(), None)}
    except OSError:
        return set()


def pode_conectar(texto):
    """Endereco de internet, sempre; da rede local, so com a permissao no .env; deste servidor, nunca."""
    ip = _de_verdade(texto)
    if (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved
            or ip in _deste_servidor()):
        return False
    return ip.is_global or (ip.is_private and config.ler_env().get(PERMITIR_REDE_LOCAL, "").strip() == "sim")


def enderecos(host, porta):
    """Os IPs do host, ja conferidos. Quem conecta usa estes, sem perguntar de novo ao DNS."""
    try:
        achados = list(dict.fromkeys(item[4][0] for item in socket.getaddrinfo(host, porta, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError) as erro:
        raise ErroDeConexao("Não achei esse endereço na internet. Confira se está escrito certo.") from erro
    if not all(map(pode_conectar, achados)):
        raise ErroDeConexao(ENDERECO_INTERNO)
    return achados


def abrir(host, porta):
    """Um socket ate o primeiro endereco que responder."""
    for ip in enderecos(host, porta):
        try:
            return socket.create_connection((ip, porta), ESPERA_DA_CONEXAO)
        except OSError:
            continue
    raise ErroDeConexao(SEM_RESPOSTA)


def conferir_certificado(texto):
    """So os certificados do arquivo enviado. Recusa o que nao for certificado."""
    if not texto.strip():
        return ""
    if "PRIVATE KEY" in texto:
        raise ErroDeConexao("Esse arquivo tem uma chave privada: não envie. Mande só o certificado do provedor.")
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        contexto.load_verify_locations(cadata=texto)
    except (ssl.SSLError, ValueError) as erro:
        raise ErroDeConexao("Não entendi esse certificado. Envie o arquivo .pem ou .crt do provedor.") from erro
    autoridades = contexto.get_ca_certs(binary_form=True)
    if not autoridades:
        raise ErroDeConexao("Esse arquivo não tem o certificado de uma autoridade (CA). Baixe o do provedor.")
    return "".join(map(ssl.DER_cert_to_PEM_cert, autoridades))


def autoridades(certificado):
    """O arquivo com quem pode assinar o certificado do banco: so a da empresa, ou as publicas."""
    if not certificado:
        return certifi.where()
    arquivo = PASTA_DOS_CERTIFICADOS / f"{hashlib.sha256(certificado.encode()).hexdigest()}.pem"
    # regravar sempre: um arquivo trocado por fora faria o Oraculo confiar em outro
    if not arquivo.exists() or arquivo.read_text(encoding="ascii") != certificado:
        PASTA_DOS_CERTIFICADOS.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(certificado, encoding="ascii")
    return str(arquivo)


def contexto_ssl(certificado):
    contexto = ssl.create_default_context(cafile=autoridades(certificado))
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    # so tira a exigencia de campos extras que muitos provedores nao poem; a conferencia continua
    contexto.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return contexto


def ip_do_oraculo():
    """O IP que os provedores veem, para a empresa liberar so ele."""
    if fixo := config.ler_env().get(IP_DO_ORACULO, "").strip():
        return {"ip": fixo, "fixo": True}
    try:
        with urllib.request.urlopen(QUEM_DIZ_O_IP, timeout=ESPERA_DA_CONEXAO) as resposta:
            return {"ip": str(ipaddress.ip_address(resposta.read(100).decode("ascii").strip())), "fixo": False}
    except (OSError, ValueError) as erro:
        raise ErroDeConexao("Não consegui descobrir o IP agora. Tente de novo.") from erro
