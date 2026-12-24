"""Gemini, do Google, pela biblioteca google-genai."""

import re
from contextlib import contextmanager

from app.nucleo.provedores.base import (
    ESPERA, MAXIMO_DA_RESPOSTA, Modelo, Provedor, Resposta, comecar_pela_pessoa,
)
from app.nucleo.provedores.erros import ErroModelo, traduzir_erros
from app.nucleo.provedores.formato import esquema_estrito

TENTATIVAS = 3  # as outras bibliotecas ja insistem sozinhas quando o provedor esta ocupado
OUTRO_USO = re.compile(r"image|tts|audio|live|embedding|robotics|computer-use")
FALAS = {"user": "user", "assistant": "model"}
TERMINOU = ("STOP", "MAX_TOKENS")


class Gemini(Provedor):
    tipo = "google"
    nome = "Gemini (Google)"
    apelido = "Gemini"
    onde_criar = "https://aistudio.google.com/apikey"
    endereco = "https://generativelanguage.googleapis.com"
    cuidado = ("Use o token de um projeto com faturamento ativo. No uso gratuito, o Google diz que aproveita o que recebe "
               "para melhorar os produtos dele.")

    @classmethod
    @contextmanager
    def _abrir(cls, token):
        from google import genai
        from google.genai import errors

        rede = {"base_url": cls.endereco, "timeout": ESPERA * 1000, "retry_options": {"attempts": TENTATIVAS}}
        with traduzir_erros(cls.nome, errors.APIError, errors.UnknownApiResponseError), genai.Client(
                api_key=token, vertexai=False, http_options=rede) as cliente:
            yield cliente

    @classmethod
    def listar(cls, token):
        with cls._abrir(token) as cliente:
            achados = [(m.name.removeprefix("models/"), m) for m in cliente.models.list()]
        return [Modelo(nome, m.display_name or nome) for nome, m in achados
                if nome.startswith("gemini-") and not OUTRO_USO.search(nome) and "generateContent" in (m.supported_actions or ())]

    @classmethod
    def pedir(cls, token, modelo, instrucoes, mensagens, formato=None, ferramentas=None, ao_receber=None):
        instrucoes, mensagens = comecar_pela_pessoa(instrucoes, mensagens)
        opcoes = {"system_instruction": instrucoes, "max_output_tokens": MAXIMO_DA_RESPOSTA}
        if formato:
            opcoes |= {"response_mime_type": "application/json", "response_json_schema": esquema_estrito(formato)}
        if ferramentas:
            opcoes["tools"] = [{"function_declarations": [{"name": nome, "description": descricao} for nome, descricao in ferramentas.items()]}]
        falas = [{"role": FALAS[m["role"]], "parts": [{"text": m["content"]}]} for m in mensagens if m["content"].strip()]
        pedacos, pedidas, uso, fim = [], [], None, None
        with cls._abrir(token) as cliente:
            for parte in cliente.models.generate_content_stream(model=modelo, contents=falas, config=opcoes):
                uso = parte.usage_metadata or uso
                fim = cls._ler(parte, pedacos, pedidas, ao_receber) or fim
        if fim not in TERMINOU:
            raise ErroModelo("O Gemini não terminou a resposta, ou se recusou a responder. Tente perguntar de outro jeito.")
        lidos, escritos = (uso.prompt_token_count or 0, (uso.candidates_token_count or 0) + (uso.thoughts_token_count or 0)) if uso else (0, 0)
        return Resposta("".join(pedacos), lidos, escritos, fim == "MAX_TOKENS", tuple(pedidas))

    @staticmethod
    def _ler(parte, pedacos, pedidas, ao_receber):
        """Junta o que chegou e devolve por que o modelo parou, se ja parou."""
        if not parte.candidates:
            return None
        candidata = parte.candidates[0]
        for pedaco in (candidata.content and candidata.content.parts) or ():
            if pedaco.function_call:
                pedidas.append(pedaco.function_call.name)
            elif pedaco.text and not pedaco.thought:  # "thought": o que ele pensou, e nao a resposta
                pedacos.append(pedaco.text)
                if ao_receber:
                    ao_receber(pedaco.text)
        return candidata.finish_reason and candidata.finish_reason.name
