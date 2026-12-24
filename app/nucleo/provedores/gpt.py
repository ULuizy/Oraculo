"""GPT, da OpenAI."""

import re

from app.nucleo.provedores.base import Modelo
from app.nucleo.provedores.familia_openai import FamiliaOpenAI

# a lista da OpenAI mistura tudo e nao diz o que cada um faz: ficam os de conversa, do 4o em diante, sem as
# copias com data. O que passar daqui e nao servir e recusado no teste, antes de guardar
CONVERSA = re.compile(r"(gpt-(4o|4\.1|[5-9]|\d\d)|o\d)")
OUTRO_USO = re.compile(r"audio|image|realtime|transcribe|tts|search|instruct|codex|-\d{4}-\d{2}-\d{2}$")


class GPT(FamiliaOpenAI):
    tipo = "openai"
    nome = "GPT (OpenAI)"
    apelido = "GPT"
    onde_criar = "https://platform.openai.com/api-keys"
    endereco = "https://api.openai.com/v1"

    @classmethod
    def listar(cls, token):
        with cls.abrir(token) as cliente:
            achados = sorted(cliente.models.list(), key=lambda m: m.created, reverse=True)  # os mais novos primeiro
        return [Modelo(m.id, m.id) for m in achados if CONVERSA.match(m.id) and not OUTRO_USO.search(m.id)]
