"""Chat no terminal. Conversa sobre qualquer assunto e consulta o banco quando preciso.

pergunta -> precisa do banco?  nao -> responde direto
                               sim -> escolhe tabelas -> SQL -> banco -> resposta

Para rodar:  iniciar.bat
"""

import json
import re
from datetime import date

from app import banco, memoria, modelo, servicos
from app.janela import Janela
from app.monitor import Monitor
from app.tela import Tela, TelaMuda, mostrar_abertura

TENTATIVAS = 2
MAXIMO_DE_TABELAS = 5
MENSAGENS_LEMBRADAS = 6  # 3 perguntas e 3 respostas
MAXIMO_POR_VALOR = 200  # caracteres de cada campo enviado ao modelo
# so o bate-papo fica solto; tabelas, SQL, numeros e memoria continuam em 0
TEMPERATURA_DA_CONVERSA = 0.7
SAUDACAO = (
    "Oi, eu sou o Oráculo. Antes de tudo: como você se chama e o que você mais quer "
    "descobrir nos dados? Se preferir, já pode mandar a pergunta."
)

FORMATO_TABELAS = {
    "type": "object",
    "properties": {"tabelas": {"type": "array", "items": {"type": "string"}}},
    "required": ["tabelas"],
}
FORMATO_SQL = {
    "type": "object",
    "properties": {"sql": {"type": "string"}},
    "required": ["sql"],
}

CONVERSA = """Responda em português.
Agora é conversa entre colegas: responda ao que a pessoa disse e termine no assunto
dela, com um comentário seu ou uma pergunta sobre o que ela contou.
Nada foi consultado: não cite de cabeça números, nomes ou registros da empresa.
O programa guarda sozinho o que vale lembrar: se pedirem para lembrar ou
esquecer algo, só confirme em uma frase."""
# o que a pessoa digita para ver a alma e a memoria do Oraculo
COMANDOS = {
    "/alma": lambda: memoria.ler(memoria.ARQUIVO_ALMA),
    "/memoria": memoria.relatorio,
}


class ConsultaFalhou(Exception):
    """O modelo nao conseguiu escrever uma consulta que funcione."""


MUDA = TelaMuda()


def resumir(texto, limite=40):
    """Encurta um texto para caber na linha da chamada."""
    texto = " ".join(texto.split())
    return texto if len(texto) <= limite else texto[:limite] + "…"


def quebrar_sql(sql):
    """Uma parte da consulta por linha, para ficar facil de ler."""
    partes = r"\s+(?=(?:FROM|WHERE|(?:LEFT |INNER )?JOIN|GROUP BY|ORDER BY|LIMIT)\b)"
    return re.sub(partes, "\n", " ".join(sql.split()), flags=re.IGNORECASE)


def consumo_da_ia():
    lidos, escritos = modelo.ultimo_uso
    return f"{lidos} tokens lidos, {escritos} escritos"


def escolher_tabelas(pergunta, historico=()):
    """Devolve as tabelas necessarias. Lista vazia = nao precisa do banco."""
    existentes = [banco.CATALOGO, *banco.listar_tabelas()]
    instrucoes = f"""Você decide se uma pergunta precisa de dados do banco da empresa.
Se precisar, escolha até {MAXIMO_DE_TABELAS} tabelas da lista, só as necessárias.
Se for conversa ou conhecimento geral, devolva a lista vazia.
Perguntas sobre o próprio banco (quantas ou quais tabelas e colunas existem)
precisam do banco: escolha {banco.CATALOGO}.

O que a pessoa já explicou:
{memoria.lembrancas_em_texto()}

Tabelas: {", ".join(existentes)}"""
    resposta = modelo.perguntar(
        instrucoes, pergunta, formato=FORMATO_TABELAS, historico=historico
    )
    escolhidas = dict.fromkeys(json.loads(resposta)["tabelas"])  # sem repetidas
    return [t for t in escolhidas if t in existentes][:MAXIMO_DE_TABELAS]


def gerar_sql(pergunta, descricao, historico=(), erro_anterior=""):
    """Pede o SQL ao modelo. Texto vazio = as tabelas nao respondem a pergunta."""
    instrucoes = f"""Você escreve consultas PostgreSQL.
Hoje é {date.today().isoformat()}.

O que a pessoa já explicou (siga quando tiver a ver com a pergunta):
{memoria.lembrancas_em_texto()}

Tabelas (a seta mostra para qual tabela a coluna aponta):
{descricao}

Regras:
- Escreva uma única consulta SELECT, só com as tabelas e colunas acima.
- Para procurar texto, use ILIKE.
- Em listas, use LIMIT {banco.MAXIMO_DE_LINHAS}.
- Se a pergunta não puder ser respondida com essas tabelas, devolva sql vazio."""
    if erro_anterior:
        instrucoes += f"\n\nSua tentativa anterior falhou, corrija:\n{erro_anterior}"

    resposta = modelo.perguntar(
        instrucoes, pergunta, formato=FORMATO_SQL, historico=historico
    )
    return json.loads(resposta)["sql"].strip()


def buscar_dados(pergunta, tela=MUDA, historico=()):
    """Devolve (sql, colunas, linhas, cortado). sql vazio = respondeu sem banco."""
    tela.passo("Decidindo se preciso do banco", f'escolher_tabelas("{resumir(pergunta)}")')
    try:
        tabelas = escolher_tabelas(pergunta, historico)
    except (ValueError, KeyError, TypeError) as falha:  # resposta mal formada
        raise ConsultaFalhou(falha) from falha
    tela.concluir(consumo_da_ia())
    if not tabelas:
        tela.detalhe("Respondendo sem consultar o banco", sempre=True)
        return "", [], [], False
    tela.detalhe(f"usa: {', '.join(tabelas)}")

    tela.passo("Lendo as tabelas", f"descrever_tabelas({', '.join(tabelas)})")
    descricao = banco.descrever_tabelas(tabelas)
    tela.detalhe(f"{len(descricao.splitlines())} tabela(s), contando as relacionadas")

    erro = ""
    for tentativa in range(TENTATIVAS):
        sql = ""
        try:
            titulo = "Tentando outra consulta" if tentativa else "Escrevendo o SQL"
            tela.passo(titulo, f'gerar_sql("{resumir(pergunta)}")')
            sql = gerar_sql(pergunta, descricao, historico, erro)
            tela.concluir(consumo_da_ia())
            if not sql:
                tela.detalhe("Respondendo sem consultar o banco: essas tabelas "
                             "não respondem a pergunta", sempre=True)
                return "", [], [], False
            tela.detalhe(quebrar_sql(sql), sql=True)

            tela.passo("Consultando o banco", f'consultar("{resumir(sql)}")')
            colunas, linhas, cortado = banco.consultar(sql)
            tela.concluir(f"{len(linhas)} linha(s)")
            tabela = [colunas, *linhas]
            tela.detalhe("\n".join(resumir(" | ".join(map(str, l)), 70) for l in tabela))
            return sql, colunas, linhas, cortado
        except (banco.ERRO_DE_CONSULTA, ValueError, KeyError) as falha:
            tela.concluir(falhou=True)
            tela.detalhe(f"a consulta falhou: {str(falha).splitlines()[0]}")
            erro = f"SQL: {sql}\nErro: {falha}"
    raise ConsultaFalhou(erro)


def redigir(pergunta, sql, colunas, linhas, escrever, historico=()):
    """Transforma o resultado do banco em uma resposta em portugues."""
    instrucoes = f"""{memoria.contexto()}

Responda em português, de forma clara e curta.
Use somente o resultado do banco informado. Não invente nada.
Se o resultado estiver vazio, diga que não há registros."""
    valores = [[str(valor)[:MAXIMO_POR_VALOR] for valor in linha] for linha in linhas]
    contexto = f"""Pergunta: {pergunta}
Consulta usada: {sql}
Colunas: {colunas}
Resultado: {valores}"""
    return modelo.perguntar(
        instrucoes, contexto, ao_receber=escrever, historico=historico
    )


def conversar(pergunta, escrever, historico=()):
    """Responde sem usar o banco."""
    instrucoes = f"{memoria.contexto()}\n\n{CONVERSA}"  # as regras ficam por ultimo
    return modelo.perguntar(
        instrucoes, pergunta, ao_receber=escrever, historico=historico,
        temperatura=TEMPERATURA_DA_CONVERSA,
    )


def responder(pergunta, tela=MUDA, historico=()):
    """Devolve a resposta em portugues, mostrando as etapas na "tela"."""
    sql, colunas, linhas, cortado = buscar_dados(pergunta, tela, historico)
    if not sql:
        tela.passo("Respondendo sem o banco", f'conversar("{resumir(pergunta)}")')
        return conversar(pergunta, tela.escrever, historico)

    tela.passo("Escrevendo a resposta", f"redigir({len(linhas)} linha(s) do banco)")
    resposta = redigir(pergunta, sql, colunas, linhas, tela.escrever, historico)
    if cortado:  # o aviso vem do programa, para nao depender do modelo
        aviso = f"\n(Atenção: considerei só os primeiros {len(linhas)} resultados.)"
        tela.escrever(aviso)
        resposta += aviso
    return resposta


def mostrar(comando):
    """Mostra o resultado de /alma ou /memoria."""
    try:
        print(f"\n{comando() or 'Ainda não há nada guardado.'}")
    except (banco.ErroBanco, OSError) as erro:
        print(f"\n{erro}")


def atender(pergunta, historico):
    """Responde na tela e guarda a conversa, sem deixar um erro derrubar o chat."""
    comando = COMANDOS.get(pergunta.lower())
    if comando:
        mostrar(comando)
        return
    tela = Tela()
    try:
        garantir_modelo(tela)  # ele sai da memoria depois de um tempo parado
        resposta = responder(pergunta, tela, tuple(historico))
        tela.encerrar()
    except (modelo.ErroModelo, banco.ErroBanco) as erro:
        tela.encerrar(str(erro))
    except ConsultaFalhou:
        tela.encerrar("IA: Não consegui montar a consulta. Tente perguntar de outro jeito.")
    except KeyboardInterrupt:  # Ctrl+C durante a resposta so interrompe ela
        tela.encerrar("(interrompido)")
    else:
        historico += [
            {"role": "user", "content": pergunta},
            {"role": "assistant", "content": resposta},
        ]
        del historico[:-MENSAGENS_LEMBRADAS]
        atualizar_memoria(pergunta)


def atualizar_memoria(pergunta):
    """Depois de responder, guarda o que a pessoa contou."""
    tela = Tela()
    try:
        tela.passo("Vendo o que vale lembrar", "aprender()")
        mudancas = memoria.aprender(pergunta)
        tela.concluir(consumo_da_ia())
        # o que mudou na memoria aparece mesmo no modo quieto
        tela.detalhe("\n".join(mudancas) or "nada novo", sempre=bool(mudancas))
    except (modelo.ErroModelo, banco.ErroBanco, OSError, ValueError, KeyError,
            TypeError) as erro:
        tela.encerrar(f"Não consegui atualizar a memória: {erro}")


def garantir_modelo(tela):
    """Carrega o modelo na memoria, mostrando a etapa, se ele nao estiver la."""
    if not modelo.esta_carregado():
        tela.passo("Carregando o modelo na memória", "carregar()")
        modelo.carregar()


def ligar_servicos():
    """Liga o que estiver desligado, mostrando cada etapa."""
    tela = Tela()
    try:
        if not servicos.banco_ligado():
            tela.passo("Ligando o banco de dados", "ligar_banco()")
            servicos.ligar_banco()
        if not servicos.ollama_ligado():
            tela.passo("Abrindo o Ollama", "ligar_ollama()")
            servicos.ligar_ollama()
        tela.encerrar()
    except OSError as erro:
        tela.encerrar(f"Não consegui ligar tudo: {erro}")


def cumprimentar(historico):
    """Na primeira conversa, o Oraculo se apresenta e puxa assunto."""
    try:
        if memoria.ja_conhece_a_pessoa():
            return
    except banco.ErroBanco as erro:
        print(f"\n{erro}")
        return
    Tela().escrever(SAUDACAO)
    print()
    # entra no historico para o modelo entender a resposta da pessoa
    historico.append({"role": "assistant", "content": SAUDACAO})


def main():
    situacao = Monitor()
    historico = []

    def preparar():
        mostrar_abertura(banco.NOME_BANCO)
        ligar_servicos()
        cumprimentar(historico)
        situacao.iniciar()  # ja vai carregando o modelo enquanto a pessoa digita

    def responder_na_janela(pergunta):
        atender(pergunta, historico)

    Janela(modelo.MODELO, situacao, preparar, responder_na_janela).abrir()


if __name__ == "__main__":
    main()
