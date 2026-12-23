"""Cria e remove quem pode entrar no chat pela web, e da os papeis.

usuarios.bat convite        gera um codigo para UMA pessoa criar a conta na tela
usuarios.bat criar EMAIL    cria (ou troca a senha) e mostra a senha UMA vez
usuarios.bat remover NOME   bloqueia; quem estava dentro sai na hora
usuarios.bat listar

usuarios.bat permitir PAPEL NOME   ex.: permitir administrador luiz
usuarios.bat revogar PAPEL NOME
No terminal, o nome e o do usuario do Windows; na web, o da conta.

usuarios.bat unir ANTIGO EMAIL   passa a conta, a memoria e os papeis de ANTIGO para o EMAIL
usuarios.bat vincular EMAIL      o terminal deste PC passa a ser essa conta
"""

import getpass
import secrets
import sys

from app.nucleo import armazem, permissoes, servicos, usuarios
from scripts import preparar_banco as preparo

DIAS_DO_CONVITE = 7


def _executar(sql, parametros=()):
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao:
        cursor = conexao.execute(sql, parametros)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def criar(nome):
    """Devolve a senha nova."""
    usuarios.validar_email(usuarios.nome_padrao(nome))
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
    return _executar(
        "SELECT nome, apelido, usuario_windows, desativado_em IS NULL FROM usuarios ORDER BY nome"
    )


def unir(antigo, email):
    """Junta o que era de ANTIGO na conta do EMAIL. Tudo ou nada; nada e apagado.

    Se ANTIGO e uma conta e o EMAIL ainda nao existe, a conta e renomeada (a senha continua).
    A memoria e os papeis passam para o EMAIL; papel repetido fica so uma vez.
    """
    antigo, email = usuarios.nome_padrao(antigo), usuarios.nome_padrao(email)
    usuarios.validar_email(email)
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao:
        existe = {nome for (nome,) in conexao.execute(
            "SELECT nome FROM usuarios WHERE nome = ANY(%s)", ([antigo, email],))}
        if antigo in existe and email in existe:
            raise SystemExit("As duas contas existem. Remova uma delas antes de unir.")
        if antigo in existe:
            conexao.execute(
                "UPDATE usuarios SET nome = %s, apelido = coalesce(apelido, initcap(%s)) "
                "WHERE nome = %s", (email, antigo, antigo))
        elif email not in existe:
            raise SystemExit(f"Não existe a conta {email}. Crie com: usuarios.bat criar {email}")
        for tabela in ("lembrancas", "papeis"):
            conexao.execute(
                f"UPDATE {tabela} SET usuario = %s WHERE lower(usuario) = %s", (email, antigo))
        conexao.execute(  # fica o papel concedido por ultimo
            "UPDATE papeis p SET revogado_em = now() WHERE revogado_em IS NULL AND EXISTS ("
            "SELECT 1 FROM papeis q WHERE q.usuario = p.usuario AND q.papel = p.papel "
            "AND q.revogado_em IS NULL AND q.id > p.id)")


def vincular(email):
    """O usuario do Windows deste PC passa a usar a conta. Devolve False se ela nao existe."""
    email = usuarios.nome_padrao(email)
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao:
        if not conexao.execute(
                "SELECT 1 FROM usuarios WHERE nome = %s AND desativado_em IS NULL", (email,)).fetchone():
            return False  # sem conta, o vinculo que ja existe fica como esta
        conexao.execute("UPDATE usuarios SET usuario_windows = NULL "
                        "WHERE lower(usuario_windows) = lower(%s)", (getpass.getuser(),))
        conexao.execute("UPDATE usuarios SET usuario_windows = %s WHERE nome = %s",
                        (getpass.getuser(), email))
    return True


def revogar(papel, nome):
    """Devolve False se a pessoa nao tinha o papel. O registro fica no historico."""
    return bool(_executar(
        "UPDATE papeis SET revogado_em = now() "
        "WHERE lower(usuario) = %s AND papel = %s AND revogado_em IS NULL",
        (usuarios.nome_padrao(nome), papel),
    ))


def permitir(papel, nome):
    revogar(papel, nome)  # para nao ficar repetido
    _executar("INSERT INTO papeis (usuario, papel) VALUES (%s, %s)",
              (usuarios.nome_padrao(nome), papel))


def listar_papeis():
    return _executar(
        "SELECT usuario, papel FROM papeis WHERE revogado_em IS NULL ORDER BY 1, 2"
    )


def main(argumentos):
    acao, *resto = argumentos or [""]
    papel = resto.pop(0) if acao in ("permitir", "revogar") and resto else ""
    antigo = resto.pop(0) if acao == "unir" and resto else ""
    nome = " ".join(resto).strip()
    da_papel = acao in ("permitir", "revogar")
    pede_nome = da_papel or acao in ("criar", "remover", "unir", "vincular")
    if (not (pede_nome or acao in ("listar", "convite")) or (pede_nome and len(nome) < 2)
            or (da_papel and papel not in permissoes.PAPEIS) or (acao == "unir" and not antigo)):
        raise SystemExit(f"{__doc__}\nPapéis: {', '.join(permissoes.PAPEIS)}")
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if acao == "convite":
        print(f"Convite: {convidar()}\nVale para uma pessoa, por {DIAS_DO_CONVITE} dias.")
    elif acao == "criar":
        senha = criar(nome)
        print(f"Usuário: {usuarios.nome_padrao(nome)}\nSenha:   {senha}\n"
              "Anote agora: ela não é mostrada de novo.")
    elif acao == "unir":
        unir(antigo, nome)
        print(f"{antigo} agora é {usuarios.nome_padrao(nome)}.")
    elif acao == "vincular":
        print(f"O terminal ({getpass.getuser()}) agora é {usuarios.nome_padrao(nome)}."
              if vincular(nome) else "Não achei essa conta ativa.")
    elif acao == "remover":
        print("Removido." if remover(nome) else "Não achei esse usuário ativo.")
    elif acao == "permitir":
        permitir(papel, nome)
        print(f"{usuarios.nome_padrao(nome)} agora é {papel}.")
    elif acao == "revogar":
        print("Revogado." if revogar(papel, nome) else "Essa pessoa não tinha esse papel.")
    else:
        for usuario, apelido, no_windows, ativo in listar():
            extras = [apelido and f"chamado de {apelido}", no_windows and f"terminal: {no_windows}",
                      None if ativo else "removido"]
            print(usuario + "".join(f"  ({e})" for e in extras if e))
        for usuario, papel in listar_papeis():
            print(f"papel: {usuario} é {papel}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except usuarios.ContaRecusada as motivo:
        raise SystemExit(str(motivo)) from None
