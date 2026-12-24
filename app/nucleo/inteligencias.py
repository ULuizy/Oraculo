"""Qual IA responde a cada empresa: a deste servidor (de sempre) ou a da nuvem que ela escolheu.

A conta Empresa cola o token dela, ve os modelos que ele alcanca e escolhe um. O token vai para o cofre e
nunca volta para a tela. Se a da nuvem falhar, ninguem cai na outra calado: a pessoa ve o motivo.
"""

import re

from app.nucleo import armazem, cofre, conexoes, empresas, gestao, modelo, usuarios
from app.nucleo.conectores import ErroDeConexao
from app.nucleo.provedores import PROVEDORES
from app.nucleo.provedores.erros import QUEM_CONFERE

TOKEN = re.compile(r"[\w.-]{20,400}", re.ASCII)
NOME_DO_MODELO = re.compile(r"[\w.:-]{1,100}", re.ASCII)
SO_UM_TESTE = "Isto é só um teste de conexão. Seja breve."
FORMATO_DO_TESTE = {"type": "object", "properties": {"certo": {"type": "boolean"}}, "required": ["certo"]}
FERRAMENTA_DO_TESTE = {"nada": "Não faz nada."}


def _dono_no_cofre(empresa):
    return f"IA da empresa {empresa}"


def _guardada(empresa):
    """(provedor, modelo, token cifrado, desde quando), ou None: a empresa usa a IA local."""
    with armazem.conexao() as conexao:
        return conexao.execute("SELECT provedor, modelo, token_cifrado, conectada_em FROM inteligencias WHERE empresa_id = %s",
                               (empresa,)).fetchone()


def _abrir_token(cifrado, empresa):
    try:
        return cofre.abrir(cifrado, _dono_no_cofre(empresa))
    except ErroDeConexao:
        raise modelo.ErroModelo(f"Não consegui abrir o token guardado da IA. {QUEM_CONFERE}") from None


def de_quem_fala():
    """A IA da nuvem da empresa de quem fala, ou None (a local)."""
    empresa = empresas.atual().id
    if not (guardada := _guardada(empresa)):
        return None
    provedor, nome, cifrado, _ = guardada
    return modelo.IA(PROVEDORES[provedor], nome, _abrir_token(cifrado, empresa))


def nome_na_tela():
    """Para a pessoa saber qual modelo responde, na nuvem ou local."""
    with armazem.conexao() as conexao:
        escolhida = conexao.execute("SELECT i.provedor, i.modelo FROM usuarios u JOIN inteligencias i ON i.empresa_id = u.empresa_id "
                                    "WHERE u.nome = %s", (armazem.dono(),)).fetchone()
    return modelo.nome_na_tela(PROVEDORES[escolhida[0]], escolhida[1]) if escolhida else modelo.nome_da_local()


def situacao():
    """O que a aba mostra. O token nunca vai junto."""
    guardada = _guardada(empresas.atual().id)
    return {
        "ia": nome_na_tela(),
        "atual": guardada and {"provedor": guardada[0], "modelo": guardada[1], "conectada_em": guardada[3].isoformat()},
        "provedores": [{"tipo": p.tipo, "nome": p.nome, "onde_criar": p.onde_criar, "cuidado": p.cuidado} for p in PROVEDORES.values()],
    }


def _preparar(tipo, token):
    """(empresa, provedor, token). Token em branco: o que ja esta guardado, so para o mesmo provedor."""
    empresa = conexoes.minha_empresa()
    provedor, token = PROVEDORES.get(tipo), token.strip()
    if not provedor:
        raise usuarios.ContaRecusada("Escolha o provedor da IA.")
    if token and not TOKEN.fullmatch(token):
        raise usuarios.ContaRecusada("Esse token não parece certo. Copie-o inteiro da página do provedor.")
    for comeco, motivo in provedor.nao_servem.items():
        if token.startswith(comeco):
            raise usuarios.ContaRecusada(motivo)
    if not token:
        guardada = _guardada(empresa)
        if not guardada or guardada[0] != tipo:
            raise usuarios.ContaRecusada("Cole o token do provedor.")
        token = _abrir_token(guardada[2], empresa)
    conexoes.contar_tentativa(empresa)
    return empresa, provedor, token


def modelos(tipo, token):
    """Os modelos que o token alcanca. Nada e guardado."""
    _, provedor, token = _preparar(tipo, token)
    achados = provedor.listar(token)
    if not achados:
        raise usuarios.ContaRecusada("O token funciona, mas não alcança nenhum modelo que sirva para o Oráculo.")
    return {"modelos": [achado._asdict() for achado in achados]}


def _testar(ia):
    """Dois pedidos minusculos, com o que o chat precisa: responder em JSON e conhecer ferramentas."""
    with modelo.usar(ia):
        modelo.perguntar(SO_UM_TESTE, "Responda em JSON, com certo = true.", formato=FORMATO_DO_TESTE)
        modelo.escolher_ferramentas(SO_UM_TESTE, "Diga oi, sem usar a ferramenta.", FERRAMENTA_DO_TESTE)


def escolher(tipo, token, nome):
    """Testa o modelo de verdade e so entao guarda."""
    if not NOME_DO_MODELO.fullmatch(nome):
        raise usuarios.ContaRecusada("Escolha um modelo da lista.")
    empresa, provedor, token = _preparar(tipo, token)
    _testar(modelo.IA(provedor, nome, token))
    gestao.chamar("escolher_ia", tipo, nome, cofre.fechar(token, _dono_no_cofre(empresa)))


def voltar_para_a_local():
    """O token guardado e apagado na hora."""
    gestao.chamar("desligar_ia")
