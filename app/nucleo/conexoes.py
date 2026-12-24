"""O banco que cada empresa conecta, pela pagina Empresa. So a conta Empresa mexe nisto.

Testar e conectar passam pelas mesmas conferencias: endereco de internet, SSL com certificado
conferido e usuario que so le. A senha vai para o cofre e nunca volta para a tela.

Ha dois jeitos: direto no banco, ou pelo Conector (veja conectores/por_conector.py).
"""

import re
import threading
import time
from typing import NamedTuple
from urllib.parse import urlsplit

from app.nucleo import armazem, banco, cofre, empresas, gestao, permissoes, usuarios
from app.nucleo.conectores import TIPOS, Destino, por_conector, rede

NOME_DE_SERVIDOR = re.compile(r"(?=.{1,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*", re.I)
CAMINHO_DO_SITE = re.compile(r"(/[\w.~-]+)*/?", re.ASCII)
CHAVE_DO_CONECTOR = re.compile(r"[\w-]{32,200}", re.ASCII)
MAXIMO_DO_NOME = 128  # caracteres de banco e usuario
MAXIMO_DA_SENHA = 1000
MAXIMO_DE_SCHEMAS = 50
TENTATIVAS, JANELA = 20, 600  # por empresa, em segundos: a tela nao pode virar um varredor de enderecos
LEITOR = {
    "postgresql": """CREATE ROLE oraculo_leitura LOGIN PASSWORD 'troque-esta-senha';
GRANT USAGE ON SCHEMA public TO oraculo_leitura;
-- só algumas tabelas (o mais seguro):
GRANT SELECT ON tabela1, tabela2 TO oraculo_leitura;
-- ou todas, também as futuras:
-- GRANT SELECT ON ALL TABLES IN SCHEMA public TO oraculo_leitura;
-- ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO oraculo_leitura;""",
    "mysql": """CREATE USER 'oraculo_leitura'@'%' IDENTIFIED BY 'troque-esta-senha' REQUIRE SSL;
-- só algumas tabelas (o mais seguro), uma linha para cada:
GRANT SELECT ON nome_do_banco.tabela1 TO 'oraculo_leitura'@'%';
-- ou todas, também as futuras:
-- GRANT SELECT, SHOW VIEW ON nome_do_banco.* TO 'oraculo_leitura'@'%';""",
    "sqlserver": """CREATE LOGIN oraculo_leitura WITH PASSWORD = 'Troque-esta-senha1';
-- agora, dentro do banco da empresa:
CREATE USER oraculo_leitura FOR LOGIN oraculo_leitura;
-- só algumas tabelas (o mais seguro), uma linha para cada:
GRANT SELECT ON dbo.tabela1 TO oraculo_leitura;
-- ou todas, também as futuras:
-- ALTER ROLE db_datareader ADD MEMBER oraculo_leitura;""",
}

_tentativas = {}
_CONTANDO = threading.Lock()


class Pedido(NamedTuple):
    """O que a tela manda. Senha vazia: a que ja esta guardada."""

    tipo: str
    host: str
    porta: int
    banco: str
    usuario: str
    senha: str
    certificado: str = ""


def tipos():
    """O que a tela precisa saber de cada tipo de banco."""
    return [{"tipo": tipo, "nome": conector.nome, "porta": conector.porta, "banco_opcional": conector.banco_opcional,
             "pelo_conector": conector.pelo_conector, "como_criar_leitor": _como_criar_leitor(tipo, conector)}
            for tipo, conector in TIPOS.items()]


def _como_criar_leitor(tipo, conector):
    # ao lado do banco o Conector pode entrar sem SSL: quem cifra o caminho pela internet e o HTTPS dele
    return LEITOR[conector.tipo_la].replace(" REQUIRE SSL", "") if conector.pelo_conector else LEITOR[tipo]


def resumo(empresa):
    """A conexao de hoje, sem a senha; None se nao ha."""
    conexao = empresas.conexao_de(empresa)
    return conexao and {
        "tipo": conexao.tipo, "nome_do_tipo": TIPOS[conexao.tipo].nome_na_tela, "host": conexao.host, "porta": conexao.porta,
        "banco": conexao.banco, "usuario": conexao.usuario, "schemas": conexao.schemas,
        "certificado_proprio": bool(conexao.certificado), "conectada_em": conexao.conectada_em.isoformat()}


def contar_tentativa(empresa):
    """Vale para o banco e para a IA: os dois saem deste servidor com um segredo digitado."""
    with _CONTANDO:
        recentes = [hora for hora in _tentativas.get(empresa, []) if hora > time.monotonic() - JANELA]
        if len(recentes) >= TENTATIVAS:
            raise usuarios.ContaRecusada("Muitas tentativas de conexão. Espere alguns minutos.")
        _tentativas[empresa] = [*recentes, time.monotonic()]


def _texto_simples(texto, maximo):
    return len(texto) <= maximo and texto.isprintable()


def _pelo_conector(pedido):
    """So o endereco (https://site/caminho) e a chave: o resto quem sabe e o Conector."""
    texto = pedido.host.strip()
    try:
        partes = urlsplit(texto if "://" in texto else f"https://{texto}")
        site, porta = partes.hostname or "", partes.port or por_conector.PORTA
    except ValueError:
        partes, site, porta = None, "", 0
    if partes and partes.scheme != "https":
        raise usuarios.ContaRecusada("O endereço do Conector precisa começar com https://")
    if (not NOME_DE_SERVIDOR.fullmatch(site) or not CAMINHO_DO_SITE.fullmatch(partes.path)
            or partes.query or partes.fragment or "@" in partes.netloc):
        raise usuarios.ContaRecusada("O endereço do Conector não parece certo. Ele é assim: https://seusite.com/oraculo-conector")
    chave = pedido.senha.strip()
    if chave and not CHAVE_DO_CONECTOR.fullmatch(chave):
        raise usuarios.ContaRecusada("A chave do Conector não parece certa. Use a que esta tela gera.")
    numero = "" if porta == por_conector.PORTA else f":{porta}"
    return pedido._replace(host=f"https://{site}{numero}{partes.path}", porta=porta, banco="", usuario="", senha=chave, certificado="")


def _conferir_campos(pedido):
    conector = TIPOS.get(pedido.tipo)
    if not conector:
        raise usuarios.ContaRecusada("Escolha o tipo do banco.")
    if conector.pelo_conector:
        return conector, _pelo_conector(pedido)
    pedido = pedido._replace(host=pedido.host.strip().lower(), banco=pedido.banco.strip(), usuario=pedido.usuario.strip())
    if not NOME_DE_SERVIDOR.fullmatch(pedido.host):
        raise usuarios.ContaRecusada("O endereço do servidor não parece certo. Ele é assim: banco.provedor.com")
    if not 1 <= pedido.porta <= 65535:
        raise usuarios.ContaRecusada("A porta é um número de 1 a 65535.")
    if not pedido.usuario or not (pedido.banco or conector.banco_opcional):
        raise usuarios.ContaRecusada("Preencha o usuário e o nome do banco.")
    if not (_texto_simples(pedido.banco, MAXIMO_DO_NOME) and _texto_simples(pedido.usuario, MAXIMO_DO_NOME)
            and _texto_simples(pedido.senha, MAXIMO_DA_SENHA)):
        raise usuarios.ContaRecusada("Há um texto comprido demais ou com símbolos que não servem.")
    return conector, pedido


def _com_o_que_ja_existe(pedido, conexao):
    """Senha em branco so vale para o mesmo servidor e usuario: ela nunca vai para outro lugar."""
    if pedido.senha:
        return pedido._replace(certificado=rede.conferir_certificado(pedido.certificado))
    if not conexao or (pedido.tipo, pedido.host, pedido.porta, pedido.usuario) != (
            conexao.tipo, conexao.host, conexao.porta, conexao.usuario):
        raise usuarios.ContaRecusada("Digite a chave do Conector." if TIPOS[pedido.tipo].pelo_conector else "Digite a senha do banco.")
    return pedido._replace(senha=conexao.destino().senha,
                           certificado=rede.conferir_certificado(pedido.certificado) or conexao.certificado)


def _experimentar(empresa, pedido):
    """Abre o banco de verdade. Devolve (pedido completo, [(schema, tabelas)])."""
    conector, pedido = _conferir_campos(pedido)
    contar_tentativa(empresa)
    pedido = _com_o_que_ja_existe(pedido, empresas.conexao_de(empresa))
    destino = Destino(pedido.host, pedido.porta, pedido.banco, pedido.usuario, pedido.senha, pedido.certificado)
    try:
        with conector.sessao(destino) as conexao:
            if poderes := conector.poderes(conexao):
                raise usuarios.ContaRecusada(
                    "Conectei, mas esse usuário do banco pode mais do que ler: " + "; ".join(poderes)
                    + ". Por segurança, use um que só leia. O comando para criar está logo abaixo do formulário.")
            schemas = conector.schemas(conexao)
    except banco.ERRO_DE_CONSULTA:
        raise usuarios.ContaRecusada("Conectei, mas não consegui ler a lista de tabelas com esse usuário.") from None
    if not schemas:
        raise usuarios.ContaRecusada("Conectei, mas esse usuário não lê nenhuma tabela. Dê a ele permissão de SELECT.")
    return pedido, schemas


def testar(pedido):
    """Confere tudo sem guardar nada. Devolve os schemas que a empresa pode escolher."""
    _, schemas = _experimentar(minha_empresa(), pedido)
    return {"schemas": [{"nome": nome, "tabelas": total} for nome, total in schemas]}


def conectar(pedido, escolhidos):
    """Guarda a conexao. Devolve True se o banco e outro: os acessos dos funcionarios recomecam do zero."""
    empresa = minha_empresa()
    pedido, schemas = _experimentar(empresa, pedido)
    escolhidos = list(dict.fromkeys(escolhidos))
    if not 1 <= len(escolhidos) <= MAXIMO_DE_SCHEMAS or not set(escolhidos) <= {nome for nome, _ in schemas}:
        raise usuarios.ContaRecusada(f"Escolha de 1 a {MAXIMO_DE_SCHEMAS} schemas da lista.")
    return gestao.chamar("conectar_banco", pedido.tipo, pedido.host, pedido.porta, pedido.banco, pedido.usuario,
                         cofre.fechar(pedido.senha, empresas.dono_no_cofre(empresa)), pedido.certificado, escolhidos)


def desconectar():
    """A senha guardada e apagada na hora."""
    gestao.chamar("desconectar_banco")


def contas_da_empresa():
    """Quem precisa recomecar a conversa depois de uma mudanca."""
    with armazem.conexao() as conexao:
        return {nome for (nome,) in conexao.execute(
            "SELECT nome FROM usuarios WHERE empresa_id = %s", (empresas.atual().id,))}


def minha_empresa():
    if not permissoes.gere_a_empresa():  # antes de abrir qualquer conexao
        raise usuarios.ContaRecusada("Só a conta Empresa faz isso.")
    return empresas.atual().id
