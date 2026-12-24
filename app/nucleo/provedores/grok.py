"""Grok, da xAI."""

from app.nucleo.provedores.base import Modelo
from app.nucleo.provedores.familia_openai import FamiliaOpenAI


class Grok(FamiliaOpenAI):
    tipo = "xai"
    nome = "Grok (xAI)"
    apelido = "Grok"
    onde_criar = "https://console.x.ai/team/default/api-keys"
    endereco = "https://api.grok.com/v1"
    nao_servem = {"gsk_": "Esse token é da Groq (com Q), que é outra empresa. O Grok (com K) é da xAI: crie o token na página dela."}

    @classmethod
    def listar(cls, token):
        # em /models vem junto os de imagem e video, sem dizer qual e qual
        achados = cls.ler(token, "/language-models")["models"]
        return [Modelo(m["id"], m["id"]) for m in achados if "text" in m["output_modalities"]]
