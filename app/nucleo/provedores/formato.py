"""As respostas em JSON: o esquema que vai para o provedor e a conferencia do que voltou.

Nem todo provedor garante o formato (a DeepSeek nao promete): quem confere e o programa.
"""

import json

TIPOS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}


def esquema_estrito(formato):
    """Os provedores exigem objetos fechados, e alguns recusam limite de itens: esse, quem confere e o programa."""
    if not isinstance(formato, dict):
        return formato
    novo = {nome: esquema_estrito(valor) for nome, valor in formato.items() if nome != "maxItems"}
    return {**novo, "additionalProperties": False} if novo.get("type") == "object" else novo


def _segue(valor, formato):
    if type(valor) is not TIPOS[formato["type"]]:  # e nao isinstance: para o Python, True tambem e um inteiro
        return False
    if formato["type"] == "array":
        return all(_segue(item, formato["items"]) for item in valor)
    if formato["type"] == "object":
        return (all(nome in valor for nome in formato["required"])
                and all(_segue(valor[nome], regra) for nome, regra in formato["properties"].items() if nome in valor))
    return True


def ler_json(texto, formato):
    """O JSON que esta no texto (ha modelo que o cerca de crases), ou None se ele nao segue o formato."""
    recorte = texto[texto.find("{"):texto.rfind("}") + 1]
    try:
        return recorte if _segue(json.loads(recorte), formato) else None
    except ValueError:
        return None
