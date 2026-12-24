"""A LLM decide sozinha de onde tirar a resposta: banco, internet, os dois ou nenhum.

Ela so pede uma ferramenta pelo nome; quem executa e o programa (veja chat.reunir).
Vale para qualquer modelo: modelo.escolher_ferramentas adapta o pedido.
"""

from app.nucleo import memoria, modelo

BANCO = "consultar_banco"
INTERNET = "pesquisar_internet"
FERRAMENTAS = {
    BANCO: "Lê o banco de dados da empresa: clientes, leads, produtos, vendas, contratos, "
           "valores, quantidades e qualquer outro registro dela, e também quais tabelas existem.",
    INTERNET: "Pesquisa na internet o que é atual ou muda: notícias, preços, cotações, clima, "
              "resultados, horários de lugares, quem ocupa um cargo.",
}


def decidir(pergunta, disponiveis, historico=(), obtido=()):
    """As ferramentas que a LLM pediu, entre as disponiveis. Lista vazia = ja pode responder."""
    instrucoes = f"""Você decide o que consultar antes de responder à última mensagem.
Quem escreve a resposta é outra etapa: aqui, só peça as ferramentas necessárias, sem
escrever nada antes. Se precisar de mais de uma, peça todas de uma vez.
- Dados da empresa: use {BANCO}. Nunca responda números ou registros dela de cabeça; se
  parecer que a resposta está nos dados dela, consulte.
- Algo atual de fora da empresa, ou pedido para pesquisar: use {INTERNET}.
- Pergunta que cruza os dois (faturamento em dólar de hoje): use as duas.
- Conversa, opinião, ajuda para escrever, contas, conhecimento que não muda, data e hora,
  perguntas sobre você (também qual IA ou modelo você usa), sobre esta conversa ou sobre a conta de quem fala: nenhuma.

A conta de quem fala com você (não procure essa pessoa no banco):
{memoria.conta_em_texto()}

O que a pessoa já explicou:
{memoria.lembrancas_em_texto()}

O que há no banco da empresa:
{memoria.dicas_do_banco()}"""
    if obtido:
        ja_feito = "\n\n".join(obtido)
        pergunta = (f"{pergunta}\n\n[Já consultado para esta mensagem]\n{ja_feito}\n\n"
                    "Peça outra ferramenta só se ainda faltar algo para responder.")
    oferecidas = {nome: FERRAMENTAS[nome] for nome in disponiveis}
    pedidas = modelo.escolher_ferramentas(instrucoes, pergunta, oferecidas, historico)
    return [nome for nome in dict.fromkeys(pedidas) if nome in oferecidas]
