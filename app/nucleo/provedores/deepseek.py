"""DeepSeek."""

from app.nucleo.provedores.base import Modelo
from app.nucleo.provedores.familia_openai import FamiliaOpenAI


class DeepSeek(FamiliaOpenAI):
    tipo = "deepseek"
    nome = "DeepSeek"
    apelido = "DeepSeek"
    onde_criar = "https://platform.deepseek.com/api_keys"
    endereco = "https://api.deepseek.com"
    cuidado = ("A política de privacidade da DeepSeek diz que ela guarda e processa dados na China, e não deixa claro "
               "se usa o que chega pela API para treinar modelos.")

    @classmethod
    def listar(cls, token):
        with cls.abrir(token) as cliente:
            return [Modelo(m.id, getattr(m, "name", None) or m.id) for m in cliente.models.list()]
