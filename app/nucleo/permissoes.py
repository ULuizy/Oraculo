"""O que cada pessoa pode mandar o Oraculo fazer, alem de consultar.

Os papeis ficam no banco "oraculo" e so sao concedidos no proprio PC (usuarios.bat
permitir). O chat so tem permissao de LER essa tabela: nem o modelo nem uma frase
digitada conseguem promover alguem. Vale com qualquer modelo.

Dados da empresa ninguem muda nem apaga. No banco do Oraculo, so o administrador apaga, e so
uma conta inteira (contas.apagar, pela funcao apagar_conta do banco); o resto, nunca.
Ferramenta nova: crie a Ferramenta, ponha em FERRAMENTAS e confira "pode" antes de usar.
"""

from typing import NamedTuple

from app.nucleo import armazem


class Ferramenta(NamedTuple):
    descricao: str
    na_web: bool = False  # o chat web tem link publico: so libere o que nao estrague nada


MUDAR_USUARIOS = Ferramenta(
    "mudar nome, e-mail e senha de qualquer usuário com /usuario, e apagar contas pela tela de "
    "administração", na_web=True
)
EDITAR_IA = Ferramenta(
    "ver e mudar a alma e a memória de qualquer usuário, pela página da tela", na_web=True
)
FERRAMENTAS = (MUDAR_USUARIOS, EDITAR_IA)
PAPEIS = {"administrador": FERRAMENTAS}  # o administrador ganha tambem as futuras


def liberadas():
    """As ferramentas que a pessoa atual pode usar de onde esta."""
    das_dela = {ferramenta for papel in armazem.papeis() for ferramenta in PAPEIS.get(papel, ())}
    return [
        ferramenta for ferramenta in FERRAMENTAS
        if ferramenta in das_dela and (ferramenta.na_web or not armazem.na_web())
    ]


def pode(ferramenta):
    return ferramenta in liberadas()


def descricao():
    """Uma frase para o modelo e para a pessoa."""
    ferramentas = liberadas()
    base = "Esta pessoa consulta os dados da empresa (só leitura) e muda a própria conta."
    if not ferramentas:
        return base
    return (f"{base} Como administradora, também pode: "
            f"{'; '.join(ferramenta.descricao for ferramenta in ferramentas)}.")
