"""Os que falam o formato da OpenAI (Responses API), pela biblioteca dela, como a documentacao de cada um ensina.

Quem herda diz o endereco e como listar os modelos; o pedido e a leitura da resposta sao os mesmos.
"""

from contextlib import contextmanager

from app.nucleo.provedores.base import ESPERA, MAXIMO_DA_RESPOSTA, Provedor, Resposta
from app.nucleo.provedores.erros import ErroModelo, traduzir_erros
from app.nucleo.provedores.formato import esquema_estrito

FIM = ("response.completed", "response.incomplete", "response.failed")
SEM_ARGUMENTOS = esquema_estrito({"type": "object", "properties": {}, "required": []})


class FamiliaOpenAI(Provedor):
    @classmethod
    @contextmanager
    def abrir(cls, token):
        import openai

        with traduzir_erros(cls.nome, openai.APIError), openai.OpenAI(
                api_key=token, base_url=cls.endereco, timeout=ESPERA) as cliente:
            yield cliente

    @classmethod
    def ler(cls, token, caminho):
        """Um endereco que so este provedor tem, como veio."""
        with cls.abrir(token) as cliente:
            return cliente.get(caminho, cast_to=object)

    @classmethod
    def pedir(cls, token, modelo, instrucoes, mensagens, formato=None, ferramentas=None, ao_receber=None):
        opcoes = {}
        if formato:
            opcoes["text"] = {"format": {"type": "json_schema", "name": "resposta", "strict": True, "schema": esquema_estrito(formato)}}
        if ferramentas:
            opcoes["tools"] = [{"type": "function", "name": nome, "description": descricao, "strict": True, "parameters": SEM_ARGUMENTOS}
                               for nome, descricao in ferramentas.items()]
        pedacos, final = [], None
        with cls.abrir(token) as cliente, cliente.responses.create(
                model=modelo, instructions=instrucoes, input=mensagens, max_output_tokens=MAXIMO_DA_RESPOSTA,
                store=False,  # a conversa nao fica guardada na conta da empresa
                stream=True, **opcoes) as fluxo:
            for evento in fluxo:
                if evento.type == "response.output_text.delta":
                    pedacos.append(evento.delta)
                    if ao_receber:
                        ao_receber(evento.delta)
                elif evento.type in FIM:
                    final = evento.response
        return cls._montar("".join(pedacos), final)

    @classmethod
    def _montar(cls, texto, final):
        if not final or final.status == "failed":
            raise ErroModelo(f"O {cls.apelido} parou no meio da resposta. Tente de novo.")
        motivo = final.incomplete_details and final.incomplete_details.reason
        if motivo == "content_filter" or any(
                parte.type == "refusal" for item in final.output if item.type == "message" for parte in item.content):
            raise ErroModelo(f"O {cls.apelido} se recusou a responder a este pedido. Tente perguntar de outro jeito.")
        return Resposta(
            texto, final.usage.input_tokens if final.usage else 0, final.usage.output_tokens if final.usage else 0,
            final.status == "incomplete", tuple(item.name for item in final.output if item.type == "function_call"))
