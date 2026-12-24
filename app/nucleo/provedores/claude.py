"""Claude, da Anthropic, pela biblioteca dela (Messages API)."""

from contextlib import contextmanager

from app.nucleo.provedores.base import (
    ESPERA, MAXIMO_DA_RESPOSTA, Modelo, Provedor, Resposta, comecar_pela_pessoa,
)
from app.nucleo.provedores.erros import ErroModelo, traduzir_erros
from app.nucleo.provedores.formato import esquema_estrito

RECUSAS = {
    "refusal": "O Claude se recusou a responder a este pedido. Tente perguntar de outro jeito.",
    "schema_enforcement_failed": "O Claude não respondeu no formato pedido. Tente de novo.",
}
CORTADAS = ("max_tokens", "model_context_window_exceeded")


class Claude(Provedor):
    tipo = "anthropic"
    nome = "Claude (Anthropic)"
    apelido = "Claude"
    onde_criar = "https://platform.claude.com/keys/api-keys"
    endereco = "https://api.anthropic.com"
    cuidado = "Ao criar o token (API key), escolha um workspace em \"Scope\". O login do Claude ou do Claude Code não serve como token."
    nao_servem = {
        "sk-ant-oat": "Esse é o token de login do Claude Code, que não serve aqui. Crie uma API key na página do provedor.",
        "sk-ant-admin": "Essa é uma chave de administração (Admin API key), que não conversa com o Claude. Crie uma API key comum na página do provedor.",
    }

    @classmethod
    @contextmanager
    def _abrir(cls, token):
        import anthropic

        with traduzir_erros(cls.nome, anthropic.APIError), anthropic.Anthropic(
                api_key=token, base_url=cls.endereco, timeout=ESPERA) as cliente:
            yield cliente

    @classmethod
    def listar(cls, token):
        with cls._abrir(token) as cliente:
            return [Modelo(m.id, m.display_name) for m in cliente.models.list()
                    if m.capabilities and m.capabilities.structured_outputs.supported]

    @classmethod
    def pedir(cls, token, modelo, instrucoes, mensagens, formato=None, ferramentas=None, ao_receber=None):
        instrucoes, mensagens = comecar_pela_pessoa(instrucoes, mensagens)
        opcoes = {}
        if formato:
            opcoes["output_config"] = {"format": {"type": "json_schema", "schema": esquema_estrito(formato)}}
        if ferramentas:
            opcoes["tools"] = [{"name": nome, "description": descricao, "input_schema": {"type": "object", "properties": {}}}
                               for nome, descricao in ferramentas.items()]
        with cls._abrir(token) as cliente, cliente.messages.stream(
                model=modelo, max_tokens=MAXIMO_DA_RESPOSTA, system=instrucoes,
                messages=[m for m in mensagens if m["content"].strip()], **opcoes) as fluxo:
            for pedaco in fluxo.text_stream:
                if ao_receber:
                    ao_receber(pedaco)
            final = fluxo.get_final_message()
        if final.stop_reason in RECUSAS:
            raise ErroModelo(RECUSAS[final.stop_reason])
        uso = final.usage
        return Resposta(
            "".join(bloco.text for bloco in final.content if bloco.type == "text"),
            uso.input_tokens + (uso.cache_creation_input_tokens or 0) + (uso.cache_read_input_tokens or 0), uso.output_tokens,
            final.stop_reason in CORTADAS, tuple(bloco.name for bloco in final.content if bloco.type == "tool_use"))
