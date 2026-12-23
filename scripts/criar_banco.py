"""Cria o banco de EXEMPLO "loja", usado para avaliar o modelo.

Para rodar (depois de preparar_banco):  .venv\\Scripts\\python -m scripts.criar_banco
"""

from app.nucleo import servicos
from scripts import preparar_banco as preparo

NOME = "loja"

ESTRUTURA = """
DROP TABLE IF EXISTS vendas;
DROP TABLE IF EXISTS produtos;

CREATE TABLE produtos (
    id      integer PRIMARY KEY,
    nome    text    NOT NULL,
    preco   numeric(10, 2) NOT NULL,
    estoque integer NOT NULL
);

CREATE TABLE vendas (
    id         integer PRIMARY KEY,
    produto_id integer NOT NULL REFERENCES produtos(id),
    quantidade integer NOT NULL,
    data       date    NOT NULL
);
CREATE INDEX vendas_do_produto ON vendas (produto_id);
"""

PRODUTOS = [
    (1, "Teclado mecânico", 249.90, 12),
    (2, "Mouse sem fio", 89.90, 40),
    (3, "Monitor 24 polegadas", 799.00, 5),
    (4, "Fone de ouvido", 159.90, 0),
    (5, "Webcam HD", 129.90, 18),
]

VENDAS = [
    (1, 1, 2, "2026-11-03"),
    (2, 2, 5, "2026-11-10"),
    (3, 3, 1, "2026-11-21"),
    (4, 4, 3, "2026-12-02"),
    (5, 2, 4, "2026-12-09"),
    (6, 5, 2, "2026-12-15"),
]


def main():
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    preparo.criar_banco_se_faltar(NOME)
    with preparo.conectar_admin(NOME) as conexao:
        conexao.execute(ESTRUTURA)
        cursor = conexao.cursor()
        # Os "%s" sao preenchidos pela biblioteca, sem montar texto a mao.
        cursor.executemany("INSERT INTO produtos VALUES (%s, %s, %s, %s)", PRODUTOS)
        cursor.executemany("INSERT INTO vendas VALUES (%s, %s, %s, %s)", VENDAS)
    preparo.criar_usuarios_do_chat()
    preparo.liberar_leitura(NOME)
    print(f'Banco de exemplo "{NOME}" criado.')


if __name__ == "__main__":
    main()
