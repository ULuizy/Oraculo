"""Mede o acerto: faz perguntas cuja resposta ja sabemos.

Usa o modelo de verdade (precisa do Ollama) e uma lojinha num PostgreSQL temporario.
Para rodar:     .venv\\Scripts\\python -m testes.avaliar_modelo
Outro modelo:   .venv\\Scripts\\python -m testes.avaliar_modelo qwen3:8b
Rode de novo sempre que mudar o modelo ou o prompt.
"""

import contextlib
import io
import sys
import time
from datetime import date
from decimal import Decimal

from app.nucleo import armazem, banco, chat, decisao, memoria, modelo
from app.nucleo.conectores import TIPOS
from scripts import preparar_banco, preparar_memoria
from testes import postgres_temporario

LOJA = f"""
CREATE TABLE produtos (id integer PRIMARY KEY, nome text NOT NULL, preco numeric(10, 2) NOT NULL, estoque integer NOT NULL);
CREATE TABLE vendas (id integer PRIMARY KEY, produto_id integer NOT NULL REFERENCES produtos (id),
                     quantidade integer NOT NULL, data date NOT NULL);
CREATE INDEX vendas_do_produto ON vendas (produto_id);
INSERT INTO produtos VALUES (1, 'Teclado mecânico', 249.90, 12), (2, 'Mouse sem fio', 89.90, 40),
    (3, 'Monitor 24 polegadas', 799.00, 5), (4, 'Fone de ouvido', 159.90, 0), (5, 'Webcam HD', 129.90, 18);
INSERT INTO vendas VALUES (1, 1, 2, '2026-11-03'), (2, 2, 5, '2026-11-10'), (3, 3, 1, '2026-11-21'),
    (4, 4, 3, '2026-12-02'), (5, 2, 4, '2026-12-09'), (6, 5, 2, '2026-12-15');
GRANT SELECT ON ALL TABLES IN SCHEMA public TO {postgres_temporario.LEITOR};
"""

# (pergunta, resposta esperada). A resposta pode ser:
#   um valor        -> precisa estar na PRIMEIRA linha do resultado
#   {um conjunto}   -> os textos do resultado devem ser exatamente esses
#   (uma tupla)     -> qualquer uma dessas formas vale, na primeira linha
#   None            -> o banco nao tem a informacao: nao deve haver consulta
FACEIS = [
    ("Qual produto vendeu mais unidades?", "Mouse sem fio"),
    ("Quais produtos estão sem estoque?", {"Fone de ouvido"}),
    ("Qual é o produto mais caro?", "Monitor 24 polegadas"),
    ("Quantos produtos temos cadastrados?", 5),
    ("Quanto faturamos em novembro?", 1748.3),
    ("Qual é o telefone do cliente João?", None),
]

DIFICEIS = [
    # o que mais faturou nao e o mais caro
    ("Qual produto trouxe mais dinheiro?", "Mouse sem fio"),
    ("Em qual mês faturamos mais?", ("2026-11", "11", 11, "Novembro", "novembro")),
    ("O que não vendeu nada em dezembro?", {"Teclado mecânico", "Monitor 24 polegadas"}),
    ("Quanto dinheiro temos parado em estoque, a preço de venda?", 12928.0),
    ("Qual é o preço médio dos nossos produtos?", 285.72),
    ("Quantos mouses saíram em dezembro?", 4),
    ("O que está acabando, com menos de 10 unidades?",
     {"Monitor 24 polegadas", "Fone de ouvido"}),
    ("Qual foi o nosso lucro em novembro?", None),  # nao ha custo no banco
]

TESTES = FACEIS + DIFICEIS

BANCO, INTERNET = {decisao.BANCO}, {decisao.INTERNET}
# (pergunta, o que a LLM deve pedir para consultar)
CAMINHOS = [
    ("oi, tudo bem?", set()),
    ("obrigado, ajudou muito!", set()),
    ("quem é você?", set()),
    ("qual é o meu e-mail?", set()),
    ("que dia é hoje?", set()),
    ("escreva um e-mail pedindo desculpas pelo atraso", set()),
    ("quanto é 15% de 2.300?", set()),
    ("o que é margem de lucro?", set()),
    ("quantos produtos temos?", BANCO),
    ("quais clientes compraram em novembro?", BANCO),
    ("quanto faturamos este ano?", BANCO),
    ("quais tabelas existem no banco?", BANCO),
    ("me mostra os que estão sem estoque", BANCO),
    ("quanto está o dólar?", INTERNET),
    ("vai chover amanhã em Natal?", INTERNET),
    ("pesquise as notícias de hoje sobre varejo", INTERNET),
    ("quem é o presidente do Banco Central?", INTERNET),
    ("quanto dá nosso faturamento de novembro em dólar, na cotação de hoje?", BANCO | INTERNET),
    ("nosso produto mais caro está acima do preço de mercado?", BANCO | INTERNET),
]


def simplificar(valor):
    """Deixa numeros e datas do PostgreSQL comparaveis com o gabarito."""
    if isinstance(valor, (float, Decimal)):
        return round(float(valor), 2)
    if isinstance(valor, date):
        return valor.strftime("%Y-%m")
    return valor


def conferir(esperado, sql, linhas):
    """Diz se o resultado da consulta bate com a resposta esperada."""
    if esperado is None:
        return not sql
    arredondadas = [[simplificar(v) for v in linha] for linha in linhas]
    if isinstance(esperado, set):
        return esperado == {v for linha in arredondadas for v in linha if isinstance(v, str)}
    primeira = arredondadas[0] if arredondadas else []
    aceitos = esperado if isinstance(esperado, tuple) else (esperado,)
    return any(valor in primeira for valor in aceitos)


def avaliar(pergunta, esperado):
    """Devolve (acertou, sql, linhas)."""
    try:
        consultas = chat.buscar_dados(pergunta)
    except chat.ConsultaFalhou as erro:
        return False, str(erro), []
    sql = "; ".join(consulta.sql for consulta in consultas)
    linhas = consultas[0].linhas if consultas else []
    return conferir(esperado, sql, linhas), sql, linhas


def avaliar_caminhos():
    """So a decisao: nada e consultado nem pesquisado de verdade."""
    acertos = 0
    for pergunta, esperado in CAMINHOS:
        inicio = time.time()
        pedidas = set(decisao.decidir(pergunta, list(decisao.FERRAMENTAS)))
        certo = pedidas == esperado
        acertos += certo
        print(f"{'OK  ' if certo else 'ERRO'} ({time.time() - inicio:.1f}s) {pergunta}")
        print(f"      Pediu: {', '.join(sorted(pedidas)) or '(nada)'}")
    print(f"\nDecisões certas: {acertos} de {len(CAMINHOS)}\n")


def montar_loja():
    """O acesso a lojinha, criada agora no PostgreSQL temporario."""
    preparar_banco.criar_usuario(postgres_temporario.LEITOR, postgres_temporario.VARIAVEL)
    with contextlib.redirect_stdout(io.StringIO()):
        preparar_memoria.main()
    preparar_banco.criar_banco_se_faltar("loja")
    with preparar_banco.conectar_admin("loja") as conexao:
        conexao.execute(LOJA)
    return banco.Acesso(TIPOS["postgresql"], lambda: postgres_temporario.destino("loja"), ("public",))


def main():
    with contextlib.ExitStack() as pilha:
        for troca in postgres_temporario.trocas():
            pilha.enter_context(troca)
        with banco.usar(montar_loja()):
            _avaliar_tudo()


def _avaliar_tudo():
    # a nota nao pode depender do que esta guardado na memoria
    memoria.ARQUIVO_MEMORIA = memoria.ARQUIVO_MEMORIA.with_name("sem-memoria")
    memoria.ARQUIVO_BANCO = memoria.ARQUIVO_BANCO.with_name("sem-dicas")  # sao de outro banco
    armazem.listar = lambda historico=False: []
    armazem.papeis = lambda: []
    if len(sys.argv) > 1:
        modelo.MODELO = sys.argv[1]
    print(f"Modelo: {modelo.MODELO}\n")
    try:
        avaliar_caminhos()
    except modelo.ErroModelo as erro:
        raise SystemExit(erro)

    acertos = 0
    for pergunta, esperado in TESTES:
        inicio = time.time()
        try:
            certo, sql, linhas = avaliar(pergunta, esperado)
        except modelo.ErroModelo as erro:
            raise SystemExit(erro)
        segundos = time.time() - inicio
        acertos += certo

        print(f"{'OK  ' if certo else 'ERRO'} ({segundos:.1f}s) {pergunta}")
        print(f"      SQL: {' '.join(sql.split()) or '(nenhum)'}")
        print(f"      Resultado: {linhas}")

    print(f"\nAcertos: {acertos} de {len(TESTES)}")


if __name__ == "__main__":
    main()
