"""A alma e a memoria do Oraculo.

oraculo/ALMA.md     quem ele e e como fala (voce edita, no arquivo ou na administracao)
oraculo/MEMORIA.md  a memoria da empresa: anotacoes que voce escreve a mao (idem)
oraculo/BANCO.md    como o banco da empresa se organiza (voce edita)
banco "oraculo"     o que ele aprendeu nas conversas (veja armazem.py)

Cada empresa tem o seu nucleo (alma e memoria), visto por todos dela e por mais ninguem. Os arquivos
acima sao da primeira; os das outras ficam em oraculo/empresas/NUMERO/. Empresa que ainda nao tem
alma propria usa o modelo, oraculo/ALMA_PADRAO.md. O aprendido e de cada pessoa, so dela.

Tudo e lido a cada pergunta. Ele so aprende com o que a PESSOA escreve,
nunca com os dados do banco.
"""

import json
import os
import shutil
from datetime import datetime

from app import config
from app.nucleo import armazem, contas, empresas, modelo, permissoes

ARQUIVO_ALMA = config.RAIZ / "oraculo" / "ALMA.md"
ARQUIVO_ALMA_PADRAO = config.RAIZ / "oraculo" / "ALMA_PADRAO.md"
ARQUIVO_MEMORIA = config.RAIZ / "oraculo" / "MEMORIA.md"
ARQUIVO_BANCO = config.RAIZ / "oraculo" / "BANCO.md"
MAXIMO_DE_ITENS = 30  # de cada tipo, para caber no contexto do modelo
MAXIMO_POR_ITEM = 150  # caracteres
MAXIMO_DO_TEXTO = 4000  # caracteres da alma ou das anotacoes, pela tela
PASTA_DAS_VERSOES = config.RAIZ / "oraculo" / "versoes_antigas"
ARGUMENTO_DO_TIPO = {"fato": "lembrar", "jeito": "jeito"}  # para guardar()
# tipo da lembranca -> (aviso de que entrou, aviso de que saiu por falta de espaco)
AVISOS = {
    "fato": ("guardei", "memória cheia, esqueci a mais antiga"),
    "jeito": ("mudei meu jeito", "deixei de lado"),
}

FORMATO = {
    "type": "object",
    "properties": {
        "lembrar": {"type": "array", "items": {"type": "string"}},
        "jeito": {"type": "array", "items": {"type": "string"}},
        "esquecer": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["lembrar", "jeito", "esquecer"],
}

IDENTIDADE = (
    "Você é o Oráculo, assistente que conversa em português e consulta "
    "o banco de dados da empresa."
)


class TextoRecusado(ValueError):
    """A mensagem diz o que corrigir."""


def ler(arquivo):
    # "utf-8-sig" aceita o arquivo salvo pelo Bloco de Notas
    return arquivo.read_text(encoding="utf-8-sig").strip() if arquivo.exists() else ""


def da_empresa(arquivo, empresa=None):
    """O mesmo arquivo, na pasta da empresa (se nao disser o numero, a de quem fala)."""
    empresa = empresa or empresas.atual().id
    if empresa == empresas.DA_CASA:
        return arquivo
    return arquivo.parent / "empresas" / str(empresa) / arquivo.name


def alma(empresa=None):
    """A alma da empresa (a de quem fala, se nao disser); sem uma propria, o modelo (nunca a alma de outra empresa)."""
    return ler(da_empresa(ARQUIVO_ALMA, empresa)) or ler(ARQUIVO_ALMA_PADRAO)


def anotacoes(arquivo=None):
    """As linhas "- " escritas a mao para a empresa (no MEMORIA.md, se nao disser outro)."""
    linhas = ler(da_empresa(arquivo or ARQUIVO_MEMORIA)).splitlines()
    return [linha[2:].strip() for linha in linhas if linha.startswith("- ")]


def dicas_do_banco():
    return _em_lista(anotacoes(ARQUIVO_BANCO)) or "(nenhuma)"


def _em_lista(textos):
    return "\n".join(f"- {texto}" for texto in textos)


def _de_tipo(lembrancas, tipo):
    return [item for item in lembrancas if item.tipo == tipo]


def _fatos_em_texto(ativas):
    fatos = [item.texto for item in _de_tipo(ativas, "fato")]
    return _em_lista([*anotacoes(), *fatos]) or "(nada ainda)"


def lembrancas_em_texto():
    """O que se sabe sobre a pessoa: anotacoes a mao e fatos aprendidos."""
    return _fatos_em_texto(armazem.listar())


def nucleo_da_empresa(empresa=None):
    return {"alma": alma(empresa), "anotacoes": ler(da_empresa(ARQUIVO_MEMORIA, empresa))}


def retrato():
    """O que a tela mostra: o nucleo da empresa e a memoria de quem fala."""
    ativas = armazem.listar()
    como_item = lambda tipo: [{"id": i.id, "texto": i.texto} for i in _de_tipo(ativas, tipo)]
    return {"empresa": empresas.atual().nome, **nucleo_da_empresa(),
            "fatos": como_item("fato"), "jeitos": como_item("jeito")}


def conferir_texto(nome, texto):
    """Levanta TextoRecusado se o texto nao serve para "nome" (alma ou anotacoes)."""
    if nome not in ("alma", "anotacoes"):
        raise TextoRecusado("Texto desconhecido.")
    if len(texto.strip()) > MAXIMO_DO_TEXTO:
        raise TextoRecusado(f"O texto pode ter até {MAXIMO_DO_TEXTO} caracteres.")
    if nome == "alma" and not texto.strip():
        raise TextoRecusado("A alma não pode ficar vazia.")


def mudar_texto(nome, texto, empresa=None):
    """Troca a alma ou as anotacoes pelo texto novo. A versao anterior fica guardada."""
    conferir_texto(nome, texto)
    arquivo = da_empresa(ARQUIVO_ALMA if nome == "alma" else ARQUIVO_MEMORIA, empresa)
    texto = texto.replace("\r\n", "\n").strip()
    if nucleo_da_empresa(empresa)[nome] == texto:  # igual ao que ja vale, mesmo que venha do modelo
        return
    antigo = arquivo.read_text(encoding="utf-8-sig") if arquivo.exists() else ""
    if antigo.strip():
        pasta = da_empresa(PASTA_DAS_VERSOES, empresa)
        pasta.mkdir(parents=True, exist_ok=True)
        copia = pasta / f"{arquivo.stem}_{datetime.now():%Y%m%d_%H%M%S}{arquivo.suffix}"
        copia.write_text(antigo, encoding="utf-8")
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    provisorio = arquivo.with_name(arquivo.name + ".novo")  # grava inteiro ou nada
    provisorio.write_text(texto + "\n", encoding="utf-8")
    os.replace(provisorio, arquivo)


def apagar_textos(empresa):
    """Os textos de uma empresa apagada, com as versoes antigas. Os da primeira ficam: sao os do projeto."""
    if empresa != empresas.DA_CASA:
        shutil.rmtree(da_empresa(ARQUIVO_ALMA, empresa).parent, ignore_errors=True)


def mudar_item(acao, item_id=None, tipo="fato", texto=""):
    """Inclui, troca ou esquece UMA lembranca. Nada e apagado: o antigo vai para o historico."""
    texto = " ".join(texto.split())
    if acao not in ("incluir", "trocar", "esquecer"):
        raise TextoRecusado("Ação desconhecida.")
    if acao != "esquecer" and not texto:
        raise TextoRecusado("Escreva o texto.")
    if acao == "incluir":
        if tipo not in ARGUMENTO_DO_TIPO:
            raise TextoRecusado("O tipo é fato ou jeito.")
        return guardar(**{ARGUMENTO_DO_TIPO[tipo]: [texto]}) or ["isso já estava guardado"]
    atual = next((item for item in armazem.listar() if item.id == item_id), None)
    if not atual:
        raise TextoRecusado("Essa lembrança não existe mais.")
    if acao == "esquecer":
        return guardar(esquecer=[item_id])
    return guardar(esquecer=[item_id], **{ARGUMENTO_DO_TIPO[atual.tipo]: [texto]})


def conta_em_texto():
    """Quem esta falando, pela conta: o modelo nao precisa procurar isso no banco."""
    conta = armazem.conta()
    if not conta:
        return "(esta pessoa não tem conta com e-mail)"
    email, apelido = conta
    return f"e-mail {email}" + (f", nome de exibição {apelido}" if apelido else "")


def ja_conhece_a_pessoa():
    return bool(anotacoes() or armazem.listar())


def contexto():
    """O que o modelo le antes de responder."""
    ativas = armazem.listar()
    partes = [IDENTIDADE, modelo.apresentacao(), f"Conta de quem fala com você: {conta_em_texto()}.",
              permissoes.descricao(), contas.PARA_O_MODELO, alma()]
    jeitos = [item.texto for item in _de_tipo(ativas, "jeito")]
    if jeitos:
        partes.append(f"Como a pessoa pediu que você aja:\n{_em_lista(jeitos)}")
    partes.append(f"O que você lembra da pessoa:\n{_fatos_em_texto(ativas)}")
    return "\n\n".join(partes)


def _ineditos(existentes, textos):
    """Arruma os textos novos e tira os que ja estao guardados."""
    conhecidos = {item.texto.casefold() for item in existentes}
    ineditos = []
    for texto in textos:
        texto = " ".join(str(texto).split())[:MAXIMO_POR_ITEM]
        if texto and texto.casefold() not in conhecidos:
            conhecidos.add(texto.casefold())
            ineditos.append(texto)
    return ineditos[-MAXIMO_DE_ITENS:]


def guardar(lembrar=(), jeito=(), esquecer=()):
    """Atualiza a memoria e devolve uma frase para cada mudanca.

    "esquecer" sao os numeros (id) das lembrancas.
    """
    ativas = armazem.listar()
    saem = [item for item in ativas if item.id in set(esquecer)]
    mudancas = [f"esqueci: {item.texto}" for item in saem]
    novas = []
    for tipo, textos in (("fato", lembrar), ("jeito", jeito)):
        restantes = [item for item in _de_tipo(ativas, tipo) if item not in saem]
        entram = _ineditos(restantes, textos)
        excesso = max(len(restantes) + len(entram) - MAXIMO_DE_ITENS, 0)
        entrou, saiu = AVISOS[tipo]
        mudancas += [f"{entrou}: {texto}" for texto in entram]
        mudancas += [f"{saiu}: {item.texto}" for item in restantes[:excesso]]
        saem += restantes[:excesso]
        novas += [(tipo, texto) for texto in entram]
    if saem or novas:
        armazem.mudar([item.id for item in saem], novas)
    return mudancas


def aprender(mensagem):
    """Pede ao modelo o que vale guardar da mensagem e guarda."""
    numeradas = "\n".join(f"{item.id}. {item.texto}" for item in armazem.listar())
    instrucoes = f"""Você cuida da memória de um assistente. Leia a mensagem que a pessoa
acabou de escrever e separe só o que vale para conversas futuras.

lembrar: fatos duradouros que a pessoa contou sobre ela, a empresa ou como ler os dados.
  Exemplo: "Ao contar leads, ignorar os apagados".
jeito: pedidos sobre como o assistente deve falar ou agir daqui para frente.
  Exemplo: "Responder em tópicos".
esquecer: números das lembranças abaixo que a pessoa pediu para apagar ou corrigiu.

Perguntas, cumprimentos e pedidos de consulta não são fatos: devolva as três listas
vazias. Não deduza nada. Nunca guarde senhas ou chaves.
Os dados da conta (e-mail, nome de exibição, permissões) vêm da própria conta e só mudam
pelo comando /usuario: nunca os guarde como fato, e pedido para mudá-los não é fato.
Qual modelo de IA responde também não é fato: o programa já informa, e ele pode mudar.

Lembranças atuais:
{numeradas or "(nenhuma)"}"""
    resposta = json.loads(modelo.perguntar(instrucoes, mensagem, formato=FORMATO))
    return guardar(resposta["lembrar"], resposta["jeito"], resposta["esquecer"])


def _data(momento):
    return f"{momento:%d/%m/%Y}"


def relatorio():
    """O que a pessoa ve com /memoria: anotacoes, o aprendido e o historico."""
    tudo = armazem.listar(historico=True)
    partes = (
        ("Sua permissão", [permissoes.descricao()]),
        ("Memória da empresa (anotações)", anotacoes()),
        ("O que aprendi", [
            f"{item.texto} ({_data(item.criada_em)})"
            for item in tudo if not item.esquecida_em
        ]),
        ("Esquecido (fica no histórico)", [
            f"{item.texto} ({_data(item.criada_em)} a {_data(item.esquecida_em)})"
            for item in tudo if item.esquecida_em
        ]),
    )
    return "\n\n".join(
        f"{titulo}:\n{_em_lista(itens) or '(nada)'}" for titulo, itens in partes
    )
