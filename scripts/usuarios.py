"""Cria e remove quem pode entrar no chat pela web.

usuarios.bat convite        gera um codigo para UMA pessoa criar a conta na tela
usuarios.bat criar NOME     cria (ou troca a senha) e mostra a senha UMA vez
usuarios.bat remover NOME   bloqueia; quem estava dentro sai na hora
usuarios.bat listar
"""

import secrets
import sys

from app import armazem, servicos, usuarios
from scripts import preparar_banco as preparo

DIAS_DO_CONVITE = 7


def _executar(sql, parametros=()):
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao:
        cursor = conexao.execute(sql, parametros)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def criar(nome):
    """Devolve a senha nova."""
    senha = secrets.token_urlsafe(12)
    _executar(
        "INSERT INTO usuarios (nome, senha_hash) VALUES (%s, %s) ON CONFLICT (nome) "
        "DO UPDATE SET senha_hash = EXCLUDED.senha_hash, desativado_em = NULL",
        (usuarios.nome_padrao(nome), usuarios.hash_da_senha(senha)),
    )
    return senha


def convidar():
    """Devolve um codigo de convite novo."""
    codigo = secrets.token_urlsafe(9)
    _executar(
        "INSERT INTO convites (codigo_hash, expira_em) VALUES (%s, now() + make_interval(days => %s))",
        (usuarios.hash_do_convite(codigo), DIAS_DO_CONVITE),
    )
    return codigo


def remover(nome):
    """Devolve False se nao havia usuario ativo com esse nome."""
    return bool(_executar(
        "UPDATE usuarios SET desativado_em = now() "
        "WHERE nome = %s AND desativado_em IS NULL",
        (usuarios.nome_padrao(nome),),
    ))


def listar():
    return _executar("SELECT nome, desativado_em IS NULL FROM usuarios ORDER BY nome")


def main(argumentos):
    acao, *resto = argumentos or [""]
    nome = " ".join(resto).strip()
    pede_nome = acao in ("criar", "remover")
    if acao not in ("listar", "convite", "criar", "remover") or (pede_nome and len(nome) < 2):
        raise SystemExit(__doc__)
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if acao == "convite":
        print(f"Convite: {convidar()}\nVale para uma pessoa, por {DIAS_DO_CONVITE} dias.")
    elif acao == "criar":
        senha = criar(nome)
        print(f"Usuário: {usuarios.nome_padrao(nome)}\nSenha:   {senha}\n"
              "Anote agora: ela não é mostrada de novo.")
    elif acao == "remover":
        print("Removido." if remover(nome) else "Não achei esse usuário ativo.")
    else:
        for usuario, ativo in listar():
            print(f"{usuario}{'' if ativo else '  (removido)'}")


if __name__ == "__main__":
    main(sys.argv[1:])
