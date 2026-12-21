"""Pesquisa na internet, pedida com /web ou quando o assunto precisa (veja chat.py).

Para fora do computador vai apenas a busca, montada so com o que a pessoa digitou:
nunca dados do banco.
A busca e feita pelo Tavily (https://tavily.com), com a chave do arquivo .env.
Paginas guardam valores velhos; por isso a cotacao de moedas vem ao vivo da
AwesomeAPI (https://docs.awesomeapi.com.br), que so recebe o codigo da moeda.
"""

import http.client
import json
import re
import urllib.error
import urllib.request
from datetime import datetime

from app import config

ENDERECO = "https://api.tavily.com/search"
MAXIMO_DE_RESULTADOS = 5
MAXIMO_POR_TRECHO = 800  # caracteres de cada pagina, para caber no contexto do modelo
ENDERECO_DE_COTACAO = "https://economia.awesomeapi.com.br/json/last/"
TITULO_DA_COTACAO = "Cotação ao vivo"
# nome que aparece -> (como reconhecer na busca, codigo da moeda)
MOEDAS = {
    "Dólar comercial": (r"\bd[óo]lar(es)?\b", "USD"),
    "Euro": (r"\beuros?\b", "EUR"),
    "Libra esterlina": (r"\blibra\b", "GBP"),
    "Bitcoin": (r"\bbitcoins?\b", "BTC"),
}
RECUSAS = {
    401: "A chave de busca foi recusada. Confira TAVILY_API_KEY no arquivo .env.",
    429: "Muitas buscas seguidas. Espere um pouco e tente de novo.",
    432: "A cota de buscas do mês acabou.",
    434: "A busca está sem capacidade agora. Tente daqui a pouco.",
}


class ErroInternet(Exception):
    """A mensagem diz o que verificar."""


def _chave():
    return config.ler_env().get("TAVILY_API_KEY", "").strip()


def configurada():
    """Ha chave para pesquisar?"""
    return bool(_chave())


def _cotacao(nome, moeda):
    momento = datetime.fromisoformat(moeda["create_date"])
    valor = f"{float(moeda['bid']):.2f}".replace(".", ",")
    return f"{nome}: R$ {valor} em {momento:%d/%m/%Y às %H:%M}."


def cotacao_ao_vivo(consulta):
    """A cotacao atual das moedas citadas, no formato de uma pagina (ou nada)."""
    pedidas = [(nome, codigo) for nome, (padrao, codigo) in MOEDAS.items()
               if re.search(padrao, consulta, re.IGNORECASE)]
    if not pedidas:
        return []
    endereco = ENDERECO_DE_COTACAO + ",".join(f"{codigo}-BRL" for _, codigo in pedidas)
    try:
        with urllib.request.urlopen(endereco, timeout=10) as resposta:
            dados = json.load(resposta)
        texto = "\n".join(_cotacao(nome, dados[f"{codigo}BRL"]) for nome, codigo in pedidas)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        texto = "O serviço de cotação não respondeu: os valores das páginas podem ser antigos."
    return [{"titulo": TITULO_DA_COTACAO, "endereco": endereco, "data": "", "trecho": texto}]


def pesquisar(consulta):
    """Devolve as paginas achadas: titulo, endereco, data e um trecho de cada."""
    chave = _chave()
    if not chave:
        raise ErroInternet("Para pesquisar, falta a linha TAVILY_API_KEY=sua_chave no "
                           "arquivo .env (a chave grátis sai em https://tavily.com).")
    pedido = {
        "query": consulta,
        "max_results": MAXIMO_DE_RESULTADOS,
        "country": "brazil",  # prefere paginas do Brasil
        "max_age_hours": 0,  # le as paginas agora, em vez de usar copias antigas
        "include_published_date": True,
    }
    ao_vivo = cotacao_ao_vivo(consulta)
    requisicao = urllib.request.Request(
        ENDERECO,
        data=json.dumps(pedido).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {chave}"},
    )
    try:
        with urllib.request.urlopen(requisicao, timeout=30) as resposta:
            return ao_vivo + [
                {"titulo": item["title"], "endereco": item["url"],
                 "data": item.get("published_date") or "",
                 "trecho": item["content"][:MAXIMO_POR_TRECHO]}
                for item in json.load(resposta)["results"]
            ]
    except urllib.error.HTTPError as erro:
        raise ErroInternet(
            RECUSAS.get(erro.code, f"A busca recusou o pedido (erro {erro.code}).")
        ) from erro
    except (OSError, http.client.HTTPException) as erro:
        raise ErroInternet("Não consegui acessar a internet.") from erro
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroInternet("A busca respondeu de um jeito inesperado.") from erro
