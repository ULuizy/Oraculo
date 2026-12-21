"""O comando /usuario: muda os dados de uma conta do Oraculo. Nunca apaga nada.

    /usuario EMAIL nome NOVO NOME      como o Oraculo chama a pessoa
    /usuario EMAIL email NOVO@EMAIL    a memoria e as permissoes vao junto
    /usuario EMAIL senha               gera uma senha nova e mostra UMA vez

Regras: cada pessoa muda a propria conta (pode escrever "eu" no lugar do e-mail); so o
administrador muda a de outra pessoa. A propria senha so se troca pelo botao Senha da tela,
que pede a senha atual. O comando nao passa pelo modelo: a senha nova nunca vai para ele.
"""

import secrets
from typing import NamedTuple

from app import armazem, banco, permissoes, usuarios

COMANDO = "/usuario"
AJUDA = ("Use: /usuario EMAIL nome NOVO NOME  |  /usuario EMAIL email NOVO@EMAIL  |  "
         "/usuario EMAIL senha\nNo lugar do e-mail, \"eu\" é a sua conta. "
         "Só o administrador muda a conta de outra pessoa.")
SENHA_PROPRIA = "A sua senha você troca no botão Senha da tela, que pede a senha atual."
SO_O_ADMINISTRADOR = "Só o administrador muda os dados de outra pessoa."


PARA_O_MODELO = (
    "Você não muda contas sozinho. Se a pessoa pedir para mudar o nome de exibição ou o e-mail "
    "dela (ou, sendo administradora, os de outra pessoa), diga que ela mesma digita o comando "
    "/usuario e mostre-o completo. Mudar a senha da própria conta é pelo botão Senha da tela. "
    "Nunca diga que ela precisa de um suporte: o comando resolve.\n" + AJUDA
)


class Resposta(NamedTuple):
    mostrar: str  # o que a pessoa le
    guardar: str  # o que fica no historico da conversa (nunca uma senha)


def eh_comando(pergunta):
    return pergunta.split(maxsplit=1)[:1] == [COMANDO]


def tratar(pergunta):
    """Executa o comando e diz o que aconteceu. Nunca levanta erro por causa da pessoa."""
    try:
        texto = _executar(pergunta.split(maxsplit=3)[1:])
    except (usuarios.ContaRecusada, banco.ErroBanco) as motivo:
        texto = str(motivo)
    return texto if isinstance(texto, Resposta) else Resposta(texto, texto)


def _executar(partes):
    if len(partes) < 2:
        return AJUDA
    eu = usuarios.nome_padrao(armazem.dono())
    alvo = eu if partes[0].casefold() == "eu" else usuarios.nome_padrao(partes[0])
    campo, valor = partes[1].casefold(), " ".join(partes[2:])
    if alvo != eu and not permissoes.pode(permissoes.MUDAR_USUARIOS):
        return SO_O_ADMINISTRADOR
    if campo == "nome" and valor:
        return f"Pronto: {alvo} agora é chamado de {usuarios.mudar_apelido(alvo, valor)}."
    if campo == "email" and valor:
        novo = usuarios.mudar_email(alvo, valor)
        armazem.esquecer_contas_do_windows()
        return f"Pronto: a conta {alvo} agora é {novo}. Entre de novo com o e-mail novo."
    if campo == "senha":
        return SENHA_PROPRIA if alvo == eu else _redefinir_senha(alvo)
    return AJUDA


def _redefinir_senha(alvo):
    nova = secrets.token_urlsafe(12)
    usuarios.redefinir_senha(alvo, nova)
    return Resposta(
        f"Senha de {alvo} redefinida: {nova}\nAnote agora: ela não é mostrada de novo.",
        f"Senha de {alvo} redefinida (ela não fica guardada na conversa).",
    )
