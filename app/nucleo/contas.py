"""Mudar contas pelo comando /usuario.

    /usuario EMAIL nome NOVO NOME      como o Oraculo chama a pessoa
    /usuario EMAIL email NOVO@EMAIL    a memoria e as permissoes vao junto
    /usuario EMAIL senha               gera uma senha provisoria e mostra UMA vez

Regras: cada pessoa muda a propria conta (pode escrever "eu" no lugar do e-mail); a conta Empresa, a
dos funcionarios dela. A propria senha so se troca pelo botao Senha da tela, que pede a senha atual.
O comando nao passa pelo modelo: a senha nova nunca vai para ele. O administrador do Oraculo tem a
pagina dele (administracao.py).
"""

from typing import NamedTuple

from app.nucleo import armazem, banco, empresas, gestao, permissoes, usuarios

COMANDO = "/usuario"
AJUDA = ("Use: /usuario EMAIL nome NOVO NOME  |  /usuario EMAIL email NOVO@EMAIL  |  "
         "/usuario EMAIL senha\nNo lugar do e-mail, \"eu\" é a sua conta. "
         "A conta de outra pessoa, só a conta Empresa dela muda.")
SENHA_PROPRIA = "A sua senha você troca no botão Senha da tela, que pede a senha atual."
SO_A_EMPRESA = "Só a conta Empresa dela muda os dados de outra pessoa."


PARA_O_MODELO = (
    "Você não muda contas sozinho. Se a pessoa pedir para mudar o nome de exibição ou o e-mail "
    "dela (ou, sendo a conta Empresa, os de um funcionário), diga que ela mesma digita o comando "
    "/usuario e mostre-o completo. Mudar a senha da própria conta é pelo botão Senha da tela. "
    "Nunca diga que ela precisa de um suporte: o comando resolve.\n" + AJUDA
)


CAMPOS = ("nome", "email", "senha")


class Resposta(NamedTuple):
    mostrar: str  # o que a pessoa le
    guardar: str  # o que fica no historico da conversa (nunca uma senha)


class Mudanca(NamedTuple):
    conta: str  # o e-mail da conta depois da mudanca
    valor: str  # o nome novo, o e-mail novo ou a senha gerada (mostrada uma vez so)


def eh_comando(pergunta):
    return pergunta.split(maxsplit=1)[:1] == [COMANDO]


def tratar(pergunta):
    """Executa o comando e diz o que aconteceu. Nunca levanta erro por causa da pessoa."""
    try:
        texto = _executar(pergunta.split(maxsplit=3)[1:])
    except (usuarios.ContaRecusada, banco.ErroBanco) as motivo:
        texto = str(motivo)
    return texto if isinstance(texto, Resposta) else Resposta(texto, texto)


def mudar(alvo, campo, valor=""):
    """Muda um dado da conta "alvo" com as regras de sempre. Levanta ContaRecusada com o motivo, dito para a pessoa."""
    eu = usuarios.nome_padrao(armazem.dono())
    if alvo != eu and not (permissoes.gere_a_empresa() and empresas.e_subconta(alvo)):
        raise usuarios.ContaRecusada(SO_A_EMPRESA)
    if campo == "nome":
        return Mudanca(alvo, usuarios.mudar_apelido(alvo, valor))
    if campo == "email":
        novo = usuarios.mudar_email(alvo, valor)
        armazem.esquecer_contas_do_windows()
        return Mudanca(novo, novo)
    if campo == "senha":
        if alvo == eu:
            raise usuarios.ContaRecusada(SENHA_PROPRIA)
        return Mudanca(alvo, gestao.gerar_senha(alvo))
    raise usuarios.ContaRecusada(f"Dá para mudar só: {', '.join(CAMPOS)}.")


def _executar(partes):
    if len(partes) < 2:
        return AJUDA
    eu = usuarios.nome_padrao(armazem.dono())
    alvo = eu if partes[0].casefold() == "eu" else usuarios.nome_padrao(partes[0])
    campo, valor = partes[1].casefold(), " ".join(partes[2:])
    if campo not in CAMPOS or (campo != "senha" and not valor):
        return AJUDA
    mudanca = mudar(alvo, campo, valor)
    if campo == "nome":
        return f"Pronto: {alvo} agora é chamado de {mudanca.valor}."
    if campo == "email":
        return f"Pronto: a conta {alvo} agora é {mudanca.conta}. Entre de novo com o e-mail novo."
    return Resposta(
        f"Senha de {alvo} redefinida: {mudanca.valor}\nAnote agora: ela não é mostrada de novo.",
        f"Senha de {alvo} redefinida (ela não fica guardada na conversa).",
    )
