"""O que a tela de administracao mostra: contas, memorias e convites do banco "oraculo".

So le. O hash da senha e o codigo dos convites nunca saem daqui (nem sao selecionados).
Mudar dados usa as funcoes de sempre (contas.mudar, memoria.mudar_item), com as mesmas regras.
Desativar conta, criar convite e dar papel continuam so no PC (usuarios.bat).
"""

from app.nucleo import armazem

SO_NO_PC = (
    ("Convidar uma empresa (cria a conta Empresa)", "usuarios.bat convite NOME_DA_EMPRESA"),
    ("Conectar o banco de uma empresa", "empresas.bat conectar"),
    ("Dar o papel Empresa a uma conta", "usuarios.bat permitir empresa EMAIL"),
    ("Desativar uma conta (nada é apagado)", "usuarios.bat remover EMAIL"),
    ("Criar um superusuário (pede o código)", "usuarios.bat superusuario EMAIL"),
    ("Tirar de administrador", "usuarios.bat revogar administrador EMAIL"),
)
MAXIMO_DE_CONVITES = 50  # os mais recentes


def _data(valor):
    return valor.isoformat() if valor else None


def contas():
    """Todas as contas, ativas e desativadas, com papeis e tamanho da memoria."""
    with armazem.conexao() as conexao:
        linhas = conexao.execute(
            "SELECT u.nome, u.apelido, u.criado_em, u.desativado_em, u.usuario_windows, "
            "  ARRAY(SELECT p.papel FROM papeis p WHERE lower(p.usuario) = u.nome "
            "        AND p.revogado_em IS NULL ORDER BY p.papel), "
            "  (SELECT count(*) FROM lembrancas l WHERE l.usuario = u.nome AND l.esquecida_em IS NULL), "
            "  (SELECT count(*) FROM lembrancas l WHERE l.usuario = u.nome AND l.esquecida_em IS NOT NULL), "
            "  e.nome "
            "FROM usuarios u LEFT JOIN empresas e ON e.id = u.empresa_id ORDER BY u.desativado_em IS NOT NULL, u.nome"
        ).fetchall()
    return [
        {"usuario": nome, "nome": apelido, "criada_em": _data(criada), "desativada_em": _data(desativada),
         "windows": windows, "papeis": papeis, "memorias": ativas, "esquecidas": esquecidas,
         "empresa": empresa}
        for nome, apelido, criada, desativada, windows, papeis, ativas, esquecidas, empresa in linhas
    ]


def convites():
    """Os convites mais recentes, sem o codigo: so validade e quem usou."""
    with armazem.conexao() as conexao:
        linhas = conexao.execute(
            "SELECT expira_em, usado_por, usado_em, "
            "  CASE WHEN usado_em IS NOT NULL THEN 'usado' "
            "       WHEN expira_em <= now() THEN 'vencido' ELSE 'valido' END "
            "FROM convites ORDER BY expira_em DESC LIMIT %s", (MAXIMO_DE_CONVITES,)
        ).fetchall()
    return [{"expira_em": _data(expira), "usado_por": quem, "usado_em": _data(quando), "situacao": situacao}
            for expira, quem, quando, situacao in linhas]


def historico_dos_papeis(usuario):
    """Todos os papeis que a conta ja teve, com datas (os revogados tambem)."""
    with armazem.conexao() as conexao:
        linhas = conexao.execute(
            "SELECT papel, concedido_em, revogado_em FROM papeis WHERE lower(usuario) = %s ORDER BY id",
            (usuario,),
        ).fetchall()
    return [{"papel": papel, "concedido_em": _data(dado), "revogado_em": _data(tirado)}
            for papel, dado, tirado in linhas]


def memoria_completa(usuario):
    """As lembrancas da conta, tambem as esquecidas, da mais nova para a mais antiga."""
    with armazem.como(usuario):
        itens = armazem.listar(historico=True)
    return [{"id": item.id, "tipo": item.tipo, "texto": item.texto, "criada_em": _data(item.criada_em),
             "esquecida_em": _data(item.esquecida_em)} for item in reversed(itens)]
