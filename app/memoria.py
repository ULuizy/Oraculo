"""A alma e a memoria do Oraculo: dois arquivos de texto em oraculo/.

ALMA.md     quem ele e e como fala (voce edita; ele acrescenta no fim)
MEMORIA.md  o que ele aprendeu nas conversas

Os dois sao lidos a cada pergunta. Ele so aprende com o que a PESSOA escreve,
nunca com os dados do banco.
"""

import json

from app import config, modelo

ARQUIVO_ALMA = config.RAIZ / "oraculo" / "ALMA.md"
ARQUIVO_MEMORIA = config.RAIZ / "oraculo" / "MEMORIA.md"
CABECALHO_DA_MEMORIA = """# Memória do Oráculo

O que ele guardou das conversas. Você pode editar ou apagar linhas.
"""
SECAO_APRENDIDA = "## Aprendido nas conversas"
MAXIMO_DE_ITENS = 30  # em cada arquivo, para caber no contexto do modelo
MAXIMO_POR_ITEM = 150  # caracteres

FORMATO = {
    "type": "object",
    "properties": {
        "lembrar": {"type": "array", "items": {"type": "string"}},
        "jeito": {"type": "array", "items": {"type": "string"}},
        "esquecer": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["lembrar", "jeito", "esquecer"],
}


def ler(arquivo):
    # "utf-8-sig" aceita o arquivo salvo pelo Bloco de Notas
    return arquivo.read_text(encoding="utf-8-sig").strip() if arquivo.exists() else ""


def _itens(texto):
    return [linha[2:].strip() for linha in texto.splitlines() if linha.startswith("- ")]


def lembrancas():
    return _itens(ler(ARQUIVO_MEMORIA))


def lembrancas_em_texto():
    return "\n".join(f"- {item}" for item in lembrancas()) or "(nada ainda)"


def contexto():
    """O que o modelo le antes de responder."""
    return f"{ler(ARQUIVO_ALMA)}\n\nO que você lembra da pessoa:\n{lembrancas_em_texto()}"


def _gravar(arquivo, inicio, itens):
    arquivo.parent.mkdir(exist_ok=True)
    lista = "".join(f"- {item}\n" for item in itens)
    arquivo.write_text(f"{inicio.strip()}\n\n{lista}", encoding="utf-8")


def _acrescentar(itens, novos):
    """Junta sem repetir. Devolve o que entrou e o que saiu por falta de espaco."""
    conhecidos = {item.casefold() for item in itens}
    entraram = []
    for novo in novos:
        novo = " ".join(str(novo).split())[:MAXIMO_POR_ITEM]
        if novo and novo.casefold() not in conhecidos:
            conhecidos.add(novo.casefold())
            entraram.append(novo)
    itens += entraram
    sairam = itens[:-MAXIMO_DE_ITENS]
    del itens[:-MAXIMO_DE_ITENS]
    return entraram, sairam


def guardar(lembrar=(), jeito=(), esquecer=()):
    """Atualiza os arquivos e devolve uma frase para cada mudanca."""
    mudancas = []

    antigas = lembrancas()
    apagar = {numero for numero in esquecer if 0 < numero <= len(antigas)}
    mantidas = [item for numero, item in enumerate(antigas, 1) if numero not in apagar]
    mudancas += [f"esqueci: {antigas[numero - 1]}" for numero in sorted(apagar)]
    entraram, sairam = _acrescentar(mantidas, lembrar)
    mudancas += [f"guardei: {item}" for item in entraram]
    mudancas += [f"memória cheia, esqueci a mais antiga: {item}" for item in sairam]
    if apagar or entraram:
        _gravar(ARQUIVO_MEMORIA, CABECALHO_DA_MEMORIA, mantidas)

    alma, _, aprendido = ler(ARQUIVO_ALMA).partition(SECAO_APRENDIDA)
    jeitos = _itens(aprendido)
    entraram, sairam = _acrescentar(jeitos, jeito)
    mudancas += [f"mudei meu jeito: {item}" for item in entraram]
    mudancas += [f"deixei de lado: {item}" for item in sairam]
    if entraram:
        _gravar(ARQUIVO_ALMA, f"{alma.strip()}\n\n{SECAO_APRENDIDA}", jeitos)
    return mudancas


def aprender(mensagem):
    """Pede ao modelo o que vale guardar da mensagem e guarda."""
    numeradas = "\n".join(f"{n}. {item}" for n, item in enumerate(lembrancas(), 1))
    instrucoes = f"""Você cuida da memória de um assistente. Leia a mensagem que a pessoa
acabou de escrever e separe só o que vale para conversas futuras.

lembrar: fatos duradouros que a pessoa contou sobre ela, a empresa ou como ler os dados.
  Exemplo: "Ao contar leads, ignorar os apagados".
jeito: pedidos sobre como o assistente deve falar ou agir daqui para frente.
  Exemplo: "Responder em tópicos".
esquecer: números das lembranças abaixo que a pessoa pediu para apagar ou corrigiu.

Perguntas, cumprimentos e pedidos de consulta não são fatos: devolva as três listas
vazias. Não deduza nada. Nunca guarde senhas ou chaves.

Lembranças atuais:
{numeradas or "(nenhuma)"}"""
    resposta = json.loads(modelo.perguntar(instrucoes, mensagem, formato=FORMATO))
    return guardar(resposta["lembrar"], resposta["jeito"], resposta["esquecer"])
