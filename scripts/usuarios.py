"""Cria e remove quem pode entrar no chat pela web, e quem administra o Oraculo. So existe aqui, no PC.

Quase tudo daqui tambem se faz na pagina /admin; so o que e do superusuario nao.

usuarios.bat codigo                   cria o codigo do superusuario, ou troca (pede o atual)
usuarios.bat superusuario EMAIL       cria um superusuario e mostra a senha UMA vez; se ja existe,
      gera outra senha (pede o codigo). Ele so entra em /admin: o e-mail nao pode ter conta no chat.
usuarios.bat tirar-superusuario EMAIL (pede o codigo)

Toda conta criada aqui e a conta de uma EMPRESA. As dos funcionarios, a propria empresa cria, na
pagina Empresa da tela.

usuarios.bat convite EMPRESA          gera um codigo para a empresa criar a conta dela na tela
usuarios.bat criar EMAIL EMPRESA      cria a conta da empresa e mostra a senha UMA vez
usuarios.bat criar EMAIL              conta que ja existe: gera outra senha
      EMPRESA e o nome dela. Se ainda nao existe, e cadastrada, sem banco: ela conecta o dela na tela.

usuarios.bat listar
usuarios.bat remover NOME             bloqueia; quem estava dentro sai na hora
usuarios.bat liberar EMAIL            a pessoa passa a ver todos os dados da empresa dela
usuarios.bat permitir empresa EMAIL   a conta passa a gerir a empresa em que esta
usuarios.bat revogar empresa EMAIL
usuarios.bat unir ANTIGO EMAIL        passa a conta, a memoria e os papeis de ANTIGO para o EMAIL
usuarios.bat vincular EMAIL           o terminal deste PC passa a ser essa conta
"""

import getpass
import secrets
import sys

import psycopg

from app.nucleo import armazem, gestao, permissoes, servicos, usuarios
from scripts import preparar_banco as preparo

CODIGO_ERRADO = "O código do superusuário não confere. Nada foi mudado."


def _executar(sql, parametros=()):
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao:
        cursor = conexao.execute(sql, parametros)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def numero_da_empresa(empresa):
    """O numero de uma empresa ativa, pelo nome ou numero."""
    achadas = _executar("SELECT id FROM empresas WHERE desativada_em IS NULL AND %s IN (id::text, lower(nome))",
                        (empresa.strip().casefold(),))
    if not achadas:
        raise SystemExit(f"Não achei a empresa {empresa}. Veja: empresas.bat listar")
    return achadas[0][0]


def empresa_da_conta(nome):
    """O numero da empresa, cadastrando-a (sem banco) se o nome e novo."""
    nome = " ".join(nome.split())
    if not nome:  # nunca escolher por conta propria: a conta mandaria na empresa errada
        raise SystemExit("Diga o nome da empresa. Veja as que existem: empresas.bat listar")
    if nome.isdigit() or _executar("SELECT 1 FROM empresas WHERE lower(nome) = %s", (nome.casefold(),)):
        return numero_da_empresa(nome)
    return _executar("INSERT INTO empresas (nome) VALUES (%s) RETURNING id", (nome,))[0][0]


def criar(nome, empresa=""):
    """Cria a conta de uma empresa ou, se a conta ja existe, troca a senha. Devolve a senha nova."""
    nome = usuarios.nome_padrao(nome)
    usuarios.validar_email(nome)
    senha = secrets.token_urlsafe(12)
    senha_hash = usuarios.hash_da_senha(senha)
    if not _executar("UPDATE usuarios SET senha_hash = %s, senha_provisoria = false, desativado_em = NULL "
                     "WHERE nome = %s", (senha_hash, nome)):
        try:
            _executar("SELECT criar_conta(%s, %s, %s, true)", (nome, senha_hash, empresa_da_conta(empresa)))
        except psycopg.errors.UniqueViolation:
            raise usuarios.ContaRecusada("Esse e-mail já é de um administrador, ou já tem memória ou papéis guardados. Use outro.") from None
    return senha


def _confere_codigo(codigo):
    """True ou False; None se ainda nao ha codigo."""
    guardado = _executar("SELECT codigo_hash FROM codigo_do_superusuario WHERE trocado_em IS NULL")
    return usuarios.senha_confere(codigo.strip(), guardado[0][0]) if guardado else None


def criar_codigo(atual=""):
    """Sorteia o codigo do superusuario e o devolve. Se ja ha um, so quem o tem pode trocar."""
    if _confere_codigo(atual) is False:
        raise SystemExit(CODIGO_ERRADO)
    novo = secrets.token_urlsafe(24)
    with preparo.conectar_admin(armazem.NOME_BANCO) as conexao, conexao.transaction():
        conexao.execute("UPDATE codigo_do_superusuario SET trocado_em = now() WHERE trocado_em IS NULL")
        conexao.execute("INSERT INTO codigo_do_superusuario (codigo_hash) VALUES (%s)",
                        (usuarios.hash_da_senha(novo),))
    return novo


def exigir_codigo(codigo):
    confere = _confere_codigo(codigo)
    if confere is None:
        raise SystemExit("Ainda não há código do superusuário. Crie antes: usuarios.bat codigo")
    if not confere:
        raise SystemExit(CODIGO_ERRADO)


def criar_superusuario(email, codigo):
    """Cria o administrador ou, se ja existe, gera outra senha (e o reativa). Devolve a senha."""
    exigir_codigo(codigo)
    email = usuarios.nome_padrao(email)
    usuarios.validar_email(email)
    senha = secrets.token_urlsafe(18)
    try:
        _executar("INSERT INTO administradores (email, senha_hash) VALUES (%s, %s) ON CONFLICT (email) "
                  "DO UPDATE SET senha_hash = excluded.senha_hash, desativado_em = NULL",
                  (email, usuarios.hash_da_senha(senha)))
    except psycopg.errors.UniqueViolation:
        raise usuarios.ContaRecusada("Esse e-mail tem conta no chat. O superusuário precisa de outro.") from None
    return senha


def tirar_superusuario(email, codigo):
    """Devolve False se nao havia esse administrador ativo."""
    exigir_codigo(codigo)
    return bool(_executar("UPDATE administradores SET desativado_em = now() WHERE email = %s AND desativado_em IS NULL",
                          (usuarios.nome_padrao(email),)))


def liberar(nome):
    """A pessoa ve tudo da empresa dela. Devolve False se nao ha essa conta ativa."""
    return bool(_executar("UPDATE usuarios SET ve_tudo = true WHERE nome = %s AND desativado_em IS NULL",
                          (usuarios.nome_padrao(nome),)))


def convidar(empresa):
    """Devolve um codigo novo, com que a empresa cria a conta dela na tela."""
    codigo = secrets.token_urlsafe(9)
    _executar(
        "INSERT INTO convites (codigo_hash, expira_em, empresa_id, para_empresa) "
        "VALUES (%s, now() + make_interval(days => %s), %s, true)",
        (usuarios.hash_do_convite(codigo), gestao.DIAS_DO_CONVITE, empresa_da_conta(empresa)),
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
            try:
                conexao.execute(
                    "UPDATE usuarios SET nome = %s, apelido = coalesce(apelido, initcap(%s)) "
                    "WHERE nome = %s", (email, antigo, antigo))
            except psycopg.errors.UniqueViolation:
                raise SystemExit("Esse e-mail é de um administrador. Use outro.") from None
        elif email not in existe:
            raise SystemExit(f"Não existe a conta {email}. Crie com: usuarios.bat criar {email} EMPRESA")
        for tabela in ("lembrancas", "papeis", "filtros_da_pessoa"):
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


def _dizer_empresa(nome):
    """Mostra em que empresa a conta manda: um nome digitado errado cria outra."""
    (nome, conectada, contas), = _executar(
        "SELECT nome, EXISTS (SELECT 1 FROM conexoes c WHERE c.empresa_id = e.id AND c.desconectada_em IS NULL), ("
        "SELECT count(*) FROM usuarios u WHERE u.empresa_id = e.id) "
        "FROM empresas e WHERE id = %s", (numero_da_empresa(nome),))
    print(f"Empresa: {nome} ({contas} conta(s), {'com' if conectada else 'ainda sem'} banco conectado)")


def _pedir_codigo(pergunta="Código do superusuário"):
    return getpass.getpass(f"{pergunta} (não aparece enquanto você digita): ")


def _mostrar_senha(nome, senha):
    print(f"Usuário: {usuarios.nome_padrao(nome)}\nSenha:   {senha}\nAnote agora: ela não é mostrada de novo.")


def _separar(argumentos):
    """(acao, primeiro, resto): o "primeiro" e o papel, a conta antiga ou o e-mail de quem tem mais dados."""
    acao, *resto = argumentos or [""]
    primeiro = resto.pop(0) if acao in ("permitir", "revogar", "unir", "criar") and resto else ""
    return acao, primeiro, " ".join(resto).strip()


def _uso_certo(acao, primeiro, resto):
    if acao in ("permitir", "revogar"):
        return primeiro == permissoes.EMPRESA and bool(resto)
    if acao == "unir":
        return bool(primeiro and resto)
    if acao == "criar":
        return bool(primeiro)
    return acao in ("listar", "codigo") or (
        acao in ("convite", "superusuario", "tirar-superusuario", "liberar", "remover", "vincular") and bool(resto))


def main(argumentos):
    acao, primeiro, resto = _separar(argumentos)
    if not _uso_certo(acao, primeiro, resto):
        raise SystemExit(__doc__)
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if acao == "convite":
        codigo = convidar(resto)
        _dizer_empresa(resto)
        print(f"Convite: {codigo}\nCria a conta dessa empresa. Vale uma vez, por {gestao.DIAS_DO_CONVITE} dias.")
    elif acao == "criar":
        _mostrar_senha(primeiro, criar(primeiro, resto))
        if resto:
            _dizer_empresa(resto)
    elif acao == "codigo":
        novo = criar_codigo("" if _confere_codigo("") is None else _pedir_codigo("Código atual"))
        print(f"Código do superusuário: {novo}\nGuarde num lugar seguro, fora deste PC: ele não é mostrado de novo.")
    elif acao == "superusuario":
        senha = criar_superusuario(resto, _pedir_codigo())
        print("Superusuário pronto. Ele entra só em /admin.")
        _mostrar_senha(resto, senha)
    elif acao == "tirar-superusuario":
        print("Não administra mais." if tirar_superusuario(resto, _pedir_codigo()) else "Não achei esse superusuário ativo.")
    elif acao == "liberar":
        print("Liberado: vê todos os dados da empresa." if liberar(resto) else "Não achei essa conta ativa.")
    elif acao == "unir":
        unir(primeiro, resto)
        print(f"{primeiro} agora é {usuarios.nome_padrao(resto)}.")
    elif acao == "vincular":
        print(f"O terminal ({getpass.getuser()}) agora é {usuarios.nome_padrao(resto)}."
              if vincular(resto) else "Não achei essa conta ativa.")
    elif acao == "remover":
        print("Removido." if remover(resto) else "Não achei esse usuário ativo.")
    elif acao == "permitir":
        permitir(primeiro, resto)
        print(f"{usuarios.nome_padrao(resto)} agora é {primeiro}.")
    elif acao == "revogar":
        print("Revogado." if revogar(primeiro, resto) else "Essa pessoa não tinha esse papel.")
    else:
        for usuario, apelido, no_windows, ativo in listar():
            extras = [apelido and f"chamado de {apelido}", no_windows and f"terminal: {no_windows}",
                      None if ativo else "removido"]
            print(usuario + "".join(f"  ({e})" for e in extras if e))
        for usuario, papel in listar_papeis():
            print(f"papel: {usuario} é {papel}")
        for (email,) in _executar("SELECT email FROM administradores WHERE desativado_em IS NULL ORDER BY 1"):
            print(f"superusuário (só em /admin): {email}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except usuarios.ContaRecusada as motivo:
        raise SystemExit(str(motivo)) from None
