"""O banco que cada empresa conecta, pela pagina Empresa. So a conta Empresa mexe nisto.

Testar e conectar passam pelas mesmas conferencias: endereco de internet, SSL com certificado
conferido e usuario que so le. A senha vai para o cofre e nunca volta para a tela.
"""

import re
import threading
import time
from typing import NamedTuple

from app.nucleo import armazem, banco, cofre, empresas, gestao, permissoes, usuarios
from app.nucleo.conectores import TIPOS, Destino, rede

NOME_DE_SERVIDOR = re.compile(r"(?=.{1,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*", re.I)
MAXIMO_DO_NOME = 128  # caracteres de banco e usuario
MAXIMO_DA_SENHA = 1000
MAXIMO_DE_SCHEMAS = 50
TENTATIVAS, JANELA = 20, 600  # por empresa, em segundos: a tela nao pode virar um varredor de enderecos
COMO_CRIAR_LEITOR = {
    "postgresql": """CREATE ROLE oraculo_leitura LOGIN PASSWORD 'troque-esta-senha';
GRANT USAGE ON SCHEMA public TO oraculo_leitura;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO oraculo_leitura;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO oraculo_leitura;
-- repita as três últimas linhas para cada schema""",
    "mysql": """CREATE USER 'oraculo_leitura'@'%' IDENTIFIED BY 'troque-esta-senha' REQUIRE SSL;
GRANT SELECT, SHOW VIEW ON nome_do_banco.* TO 'oraculo_leitura'@'%';""",
    "sqlserver": """CREATE LOGIN oraculo_leitura WITH PASSWORD = 'Troque-esta-senha1';
-- agora, dentro do banco da empresa:
CREATE USER oraculo_leitura FOR LOGIN oraculo_leitura;
ALTER ROLE db_datareader ADD MEMBER oraculo_leitura;""",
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
             "como_criar_leitor": COMO_CRIAR_LEITOR[tipo]} for tipo, conector in TIPOS.items()]


def resumo(empresa):
    """A conexao de hoje, sem a senha; None se nao ha."""
    conexao = empresas.conexao_de(empresa)
    return conexao and {
        "tipo": conexao.tipo, "nome_do_tipo": TIPOS[conexao.tipo].nome, "host": conexao.host, "porta": conexao.porta,
        "banco": conexao.banco, "usuario": conexao.usuario, "schemas": conexao.schemas,
        "certificado_proprio": bool(conexao.certificado), "conectada_em": conexao.conectada_em.isoformat()}


def _contar_tentativa(empresa):
    with _CONTANDO:
        recentes = [hora for hora in _tentativas.get(empresa, []) if hora > time.monotonic() - JANELA]
        if len(recentes) >= TENTATIVAS:
            raise usuarios.ContaRecusada("Muitas tentativas de conexão. Espere alguns minutos.")
        _tentativas[empresa] = [*recentes, time.monotonic()]


def _texto_simples(texto, maximo):
    return len(texto) <= maximo and texto.isprintable()


def _conferir_campos(pedido):
    conector = TIPOS.get(pedido.tipo)
    if not conector:
        raise usuarios.ContaRecusada("Escolha o tipo do banco.")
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
        raise usuarios.ContaRecusada("Digite a senha do banco.")
    return pedido._replace(senha=conexao.destino().senha,
                           certificado=rede.conferir_certificado(pedido.certificado) or conexao.certificado)


def _experimentar(empresa, pedido):
    """Abre o banco de verdade. Devolve (pedido completo, [(schema, tabelas)])."""
    conector, pedido = _conferir_campos(pedido)
    _contar_tentativa(empresa)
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
    _, schemas = _experimentar(_minha_empresa(), pedido)
    return {"schemas": [{"nome": nome, "tabelas": total} for nome, total in schemas]}


def conectar(pedido, escolhidos):
    """Guarda a conexao. Devolve True se o banco e outro: os acessos dos funcionarios recomecam do zero."""
    empresa = _minha_empresa()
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


def _minha_empresa():
    if not permissoes.pode(permissoes.GERIR_EMPRESA):  # antes de abrir qualquer conexao
        raise usuarios.ContaRecusada("Só a conta Empresa faz isso.")
    return empresas.atual().id
