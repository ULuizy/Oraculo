"""O que cada pessoa pode mandar o Oraculo fazer, alem de consultar.

Os papeis ficam no banco "oraculo". O chat so tem permissao de LER essa tabela: nem o modelo nem uma
frase digitada promovem alguem. Quem administra o Oraculo inteiro nem tem conta aqui: entra por outra
porta (administradores.py) e nao conversa.

Dados da empresa ninguem muda nem apaga. No banco do Oraculo, so se apaga uma conta inteira, por
funcoes do banco: o administrador, qualquer uma; a conta Empresa, as dos funcionarios dela.
"""

from app.nucleo import armazem

EMPRESA = "empresa"
GERIR_EMPRESA = (
    "cuidar das contas dos funcionários da própria empresa (criar, mudar nome, e-mail e senha, desativar, apagar, "
    "definir o que cada pessoa vê) e conectar o banco de dados dela, pela página Empresa")


def gere_a_empresa():
    return EMPRESA in armazem.papeis()


def descricao():
    """Uma frase para o modelo e para a pessoa."""
    base = "Esta pessoa consulta os dados da empresa (só leitura) e muda a própria conta."
    return f"{base} Também pode: {GERIR_EMPRESA}." if gere_a_empresa() else base
