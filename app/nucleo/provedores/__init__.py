"""As IAs da nuvem: um arquivo por provedor.

base.py            o contrato que todos cumprem e o que e igual em todos
erros.py           as falhas de qualquer um, em portugues
formato.py         as respostas em JSON
familia_openai.py  o que e comum a quem fala o formato da OpenAI (GPT, Grok, DeepSeek)

Provedor novo: um arquivo com uma classe que herda de Provedor (ou de FamiliaOpenAI), e ela em PROVEDORES.
A tela, o /admin e os testes de testes/test_nuvem.py se montam a partir desta lista.
"""

from app.nucleo.provedores.claude import Claude
from app.nucleo.provedores.deepseek import DeepSeek
from app.nucleo.provedores.gemini import Gemini
from app.nucleo.provedores.gpt import GPT
from app.nucleo.provedores.grok import Grok

PROVEDORES = {provedor.tipo: provedor for provedor in (GPT, Claude, Gemini, Grok, DeepSeek)}
