"""O que o administrador muda em /admin. O que ele so le esta em secoes.py.

Quem muda e uma funcao do banco (scripts/preparar_memoria.py), que confere la dentro se quem pede e
administrador. Criar administrador continua so no PC (usuarios.bat superusuario).
"""

import secrets

from app.nucleo import armazem, gestao, memoria, secoes, usuarios

CONFIRMACAO = "apagar"  # o que se escreve na tela antes de apagar


def abrir_empresa(numero):
    """A ficha da empresa e o nucleo da IA dela, que fica em arquivos."""
    return {**secoes.abrir("empresas", numero), **memoria.nucleo_da_empresa(numero)}


def _apelido(texto):
    """O nome de exibicao arrumado; vazio e "sem nome"."""
    texto = " ".join(texto.split())
    if len(texto) > usuarios.MAXIMO_DO_APELIDO:
        raise usuarios.ContaRecusada(f"O nome pode ter até {usuarios.MAXIMO_DO_APELIDO} caracteres.")
    return texto or None


def criar_conta(quem, email, empresa):
    """Cria a conta Empresa de uma empresa (as de funcionario, so ela cria). Devolve a senha provisoria."""
    email = usuarios.nome_padrao(email)
    usuarios.validar_email(email)
    nova = secrets.token_urlsafe(12)
    gestao.chamar("admin_criar_conta", email, usuarios.hash_da_senha(nova), empresa, quem=quem)
    return nova


def salvar_conta(quem, alvo, nome, email, papel_empresa, ativa):
    """Grava o formulario da conta de uma vez. Devolve o e-mail depois da mudanca."""
    email = usuarios.nome_padrao(email)
    if email != alvo:  # as contas antigas, sem e-mail, continuam valendo
        usuarios.validar_email(email)
    gestao.chamar("admin_salvar_conta", alvo, _apelido(nome), email, papel_empresa, ativa, quem=quem)
    armazem.esquecer_contas_do_windows()
    return email


def _senha_para(alvo, nova):
    """A escolhida pelo administrador, conferida; vazia, uma sorteada."""
    if nova:
        usuarios.validar_senha(alvo, nova)
    return nova or secrets.token_urlsafe(12)


def mudar_senha(quem, conta, nova, provisoria):
    """Provisoria: a pessoa entra com ela e cria a propria. Devolve a senha, para mostrar uma vez."""
    nova = _senha_para(conta, nova)
    gestao.chamar("admin_mudar_senha", conta, usuarios.hash_da_senha(nova), provisoria, quem=quem)
    return nova


def mudar_senha_de_administrador(quem, email, nova):
    """A de outro administrador; a propria pede a atual (administradores.trocar_senha)."""
    nova = _senha_para(email, nova)
    gestao.chamar("admin_mudar_senha_de_administrador", email, usuarios.hash_da_senha(nova), quem=quem)
    return nova


# secao -> as contas de quem perde o acesso ou passa a ver outra coisa quando algo dela e apagado
CONTAS_TOCADAS = {
    "contas": "SELECT nome FROM usuarios WHERE nome = ANY(%s)",
    "empresas": "SELECT nome FROM usuarios WHERE empresa_id = ANY(%s)",
    "filtros": "SELECT usuario FROM filtros_da_pessoa WHERE id = ANY(%s)",
    "bancos": "SELECT u.nome FROM usuarios u JOIN conexoes c ON c.empresa_id = u.empresa_id WHERE c.id = ANY(%s)",
}


def apagar(quem, secao, chaves, confirmacao):
    """Apaga para sempre. Devolve (quantos registros, as contas tocadas)."""
    if confirmacao.strip().casefold() != CONFIRMACAO:
        raise usuarios.ContaRecusada(f"Para apagar, escreva {CONFIRMACAO}.")
    contas = []
    if secao in CONTAS_TOCADAS:
        with armazem.conexao() as conexao:
            contas = [conta for (conta,) in conexao.execute(CONTAS_TOCADAS[secao], (chaves,))]
    apagados = gestao.chamar("admin_apagar", secao, [str(chave) for chave in chaves], quem=quem)
    if secao == "empresas":
        for numero in chaves:
            memoria.apagar_textos(numero)
    armazem.esquecer_contas_do_windows()
    return apagados, contas


def criar_empresa(quem, nome):
    """Devolve o numero dela. Nasce ativa, sem banco e com a alma modelo."""
    return gestao.chamar("admin_salvar_empresa", None, usuarios.nome_da_empresa(nome), True, quem=quem)


def salvar_empresa(quem, numero, nome, ativa, alma, anotacoes):
    """Grava o formulario da empresa: a ficha no banco e o nucleo da IA nos arquivos dela."""
    nome, textos = usuarios.nome_da_empresa(nome), {"alma": alma, "anotacoes": anotacoes}
    for qual, texto in textos.items():  # antes de gravar qualquer coisa
        memoria.conferir_texto(qual, texto)
    gestao.chamar("admin_salvar_empresa", numero, nome, ativa, quem=quem)
    for qual, texto in textos.items():
        memoria.mudar_texto(qual, texto, numero)


def convidar(quem, empresa):
    """O codigo com que a empresa cria a conta dela (mostrado uma vez so)."""
    codigo = secrets.token_urlsafe(9)
    gestao.chamar("admin_criar_convite", usuarios.hash_do_convite(codigo), gestao.DIAS_DO_CONVITE, empresa, quem=quem)
    return codigo


def _mudar_memoria(conta, acao, *item):
    if usuarios.hash_guardado(conta) is None:
        raise usuarios.ContaRecusada(usuarios.SEM_CONTA)
    with armazem.como(conta):
        return memoria.mudar_item(acao, *item)


def criar_memoria(conta, tipo, texto):
    """Devolve o que mudou, para a tela contar."""
    return _mudar_memoria(usuarios.nome_padrao(conta), "incluir", None, tipo, texto)


def trocar_memoria(numero, texto):
    """A antiga vai para as esquecidas. Devolve o que mudou, para a tela contar."""
    memoria_antiga = secoes.abrir("memorias", numero)
    return _mudar_memoria(memoria_antiga["conta"], "trocar", numero, memoria_antiga["tipo"], texto)


def agir_nas_contas(quem, acao, contas):
    """Cada "agir" faz a acao em varios registros e devolve quantos mudaram."""
    secoes.conferir_acao("contas", acao)
    return gestao.chamar("admin_agir_nas_contas", contas, acao, quem=quem)


def agir_nas_empresas(quem, acao, numeros):
    secoes.conferir_acao("empresas", acao)
    return gestao.chamar("admin_ativar_empresas", numeros, acao == "ativar", quem=quem)


def agir_nas_memorias(acao, numeros):
    secoes.conferir_acao("memorias", acao)
    with armazem.conexao() as conexao:
        return conexao.execute("UPDATE lembrancas SET esquecida_em = now() WHERE id = ANY(%s) AND esquecida_em IS NULL",
                               (numeros,)).rowcount


def contas_das_empresas(numeros):
    with armazem.conexao() as conexao:
        return [nome for (nome,) in conexao.execute("SELECT nome FROM usuarios WHERE empresa_id = ANY(%s)", (numeros,))]
