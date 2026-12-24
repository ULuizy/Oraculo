"""O que a conta Empresa (o "gestor", no codigo) faz: contas dos funcionarios, e o que
cada um ve.

O gestor tambem gera senha (provisoria) e apaga contas de funcionarios.

Toda mudanca passa por uma funcao do banco "oraculo", que confere la dentro se quem pede e gestor e
se a conta e da empresa dele (scripts/preparar_memoria.py). O gestor nunca le a memoria de ninguem.
"""

import secrets

import psycopg
from psycopg.types.json import Jsonb

from app.nucleo import armazem, empresas, filtros, usuarios

DIAS_DO_CONVITE = 7
MAXIMO_DE_VALORES = 200  # por filtro
MAXIMO_DO_TEXTO = 100  # caracteres do nome do filtro e de cada valor


def chamar(funcao, *valores, quem=None):
    """Chama uma funcao do banco em nome de "quem" (se nao disser, quem fala). A recusa dela ja vem pronta para mostrar."""
    lugares = ", ".join(["%s"] * (len(valores) + 1))
    with armazem.conexao() as conexao:
        try:
            return conexao.execute(f"SELECT {funcao}({lugares})", (quem or armazem.dono(), *valores)).fetchone()[0]
        except psycopg.errors.UniqueViolation:
            raise usuarios.ContaRecusada(usuarios.EMAIL_EM_USO) from None
        except psycopg.errors.RaiseException as recusa:
            raise usuarios.ContaRecusada(recusa.diag.message_primary) from None


def painel():
    """O que a pagina Empresa mostra. So contas da empresa de quem pede."""
    empresa = empresas.atual()
    with armazem.conexao() as conexao:
        contas = conexao.execute(
            "SELECT u.nome, u.apelido, u.criado_em, u.desativado_em, u.ve_tudo, "
            "  ARRAY(SELECT p.papel FROM papeis p WHERE lower(p.usuario) = u.nome "
            "        AND p.revogado_em IS NULL ORDER BY p.papel), "
            "  (SELECT coalesce(jsonb_agg(jsonb_build_object('nome', f.nome, 'valores', f.valores, 'regras', f.regras) ORDER BY f.nome), '[]') "
            "   FROM filtros_da_pessoa f WHERE f.usuario = u.nome AND f.removido_em IS NULL) "
            "FROM usuarios u WHERE u.empresa_id = %s ORDER BY u.desativado_em IS NOT NULL, u.nome",
            (empresa.id,)).fetchall()
        pessoas = [
            {"usuario": nome, "nome": apelido, "criada_em": criada.isoformat(), "ativa": not desativada,
             "ve_tudo": ve_tudo, "papeis": papeis, "filtros": filtros_dela}
            for nome, apelido, criada, desativada, ve_tudo, papeis, filtros_dela in contas]
        convites = conexao.execute(
            "SELECT expira_em FROM convites WHERE empresa_id = %s AND usado_em IS NULL "
            "AND expira_em > now() ORDER BY expira_em", (empresa.id,)).fetchall()
    return {"eu": armazem.dono(), "empresa": empresa.nome, "conectada": bool(empresas.conexao_de(empresa.id)), "pessoas": pessoas,
            "convites": [expira.isoformat() for (expira,) in convites]}


def estrutura():
    """{"schema.tabela": [colunas]} do banco da empresa, para o gestor escolher onde um filtro se aplica."""
    tabelas = empresas.acesso(so_da_empresa=True).tabelas
    return {chave: list(tabelas[chave].colunas) for chave in sorted(tabelas)}


def alcance(escolhidos):
    """Com esses filtros, que tabelas a pessoa ve em parte, inteiras e quais ficam bloqueadas."""
    if not escolhidos:
        raise usuarios.ContaRecusada("Crie um filtro primeiro. Sem filtro, a pessoa não vê nada.")
    acesso = empresas.acesso(so_da_empresa=True)
    por_filtro = [filtros.condicoes_do_filtro(filtro, acesso.tabelas, acesso.estrutura.ligacoes)
                  for filtro in _com_regras_certas(escolhidos, estrutura())] if acesso.conectado else []
    visiveis = {tabela for tabela in acesso.tabelas if all(tabela in condicoes for condicoes in por_filtro)}
    livres = {tabela for tabela in visiveis if all(condicoes[tabela] is filtros.LIVRE for condicoes in por_filtro)}
    return {"filtradas": sorted(visiveis - livres), "livres": sorted(livres),
            "bloqueadas": sorted(set(acesso.tabelas) - visiveis)}


def criar_funcionario(email):
    """Cria a conta de um funcionario, que ainda nao ve nada. Devolve a senha provisoria dele."""
    email = usuarios.nome_padrao(email)
    usuarios.validar_email(email)
    nova = secrets.token_urlsafe(12)
    chamar("criar_subconta", email, usuarios.hash_da_senha(nova))
    return nova


def convidar():
    """Devolve o codigo com que um funcionario cria a propria conta (mostrado uma vez so)."""
    codigo = secrets.token_urlsafe(9)
    chamar("criar_convite", usuarios.hash_do_convite(codigo), DIAS_DO_CONVITE)
    return codigo


def mudar_gestor(alvo, ligar):
    chamar("mudar_gestor", alvo, ligar)


def ativar(alvo, ligar):
    """Desativar nao apaga nada: a memoria e os filtros da pessoa ficam."""
    chamar("ativar_conta", alvo, ligar)


def gerar_senha(alvo):
    """Devolve uma senha provisoria, mostrada uma vez: a pessoa entra com ela e cria a propria."""
    nova = secrets.token_urlsafe(12)
    chamar("gerar_senha", alvo, usuarios.hash_da_senha(nova))
    return nova


def apagar(alvo):
    """Apaga para sempre a conta de um funcionario e a memoria dele."""
    chamar("apagar_subconta", alvo)


def _limpos(valores):
    limpos = tuple(dict.fromkeys(filter(None, (valor.strip() for valor in valores))))
    if not 1 <= len(limpos) <= MAXIMO_DE_VALORES or max(map(len, limpos)) > MAXIMO_DO_TEXTO:
        raise usuarios.ContaRecusada(
            f"Cada filtro precisa de 1 a {MAXIMO_DE_VALORES} valores, de até {MAXIMO_DO_TEXTO} letras.")
    return limpos


def _com_regras_certas(escolhidos, colunas):
    """Os filtros com o nome arrumado. Recusa nome repetido e tabela ou coluna que nao existe."""
    certos = {}
    for filtro in escolhidos:
        nome = " ".join(filtro.nome.split()).casefold()
        if not 1 <= len(nome) <= MAXIMO_DO_TEXTO or nome in certos:
            raise usuarios.ContaRecusada("Dê a cada filtro um nome curto e só dele, como vendedor ou filial.")
        for tabela, coluna in filtro.regras.items():
            if not any(tabela in (t, filtros.TODAS) and (coluna in nomes or (coluna is filtros.LIVRE and tabela == t))
                       for t, nomes in colunas.items()):
                raise usuarios.ContaRecusada(
                    f"No filtro {nome}, escolha uma tabela e uma coluna que existam no banco da empresa.")
        if not any(filtro.regras.values()):  # so tabelas livres nao restringem nada
            raise usuarios.ContaRecusada(f"Diga em qual coluna o filtro {nome} se aplica.")
        certos[nome] = filtro._replace(nome=nome)
    return list(certos.values())


def mudar_acesso(alvo, ve_tudo, escolhidos=()):
    """Define o que a pessoa ve: tudo da empresa, ou so o que passar pelos filtros, que sao so dela."""
    escolhidos = [] if ve_tudo else [filtro._replace(valores=_limpos(filtro.valores)) for filtro in escolhidos]
    if escolhidos:
        escolhidos = _com_regras_certas(escolhidos, estrutura())
        _experimentar(escolhidos)
    chamar("mudar_acesso", alvo, ve_tudo, Jsonb(
        {filtro.nome: {"valores": filtro.valores, "regras": filtro.regras} for filtro in escolhidos}))


def _experimentar(escolhidos):
    """Um valor que nao serve para a coluna (letra onde ha numero) e recusado agora, e nao na pergunta."""
    acesso = empresas.acesso(so_da_empresa=True)
    with acesso.sessao() as conexao:
        for filtro in escolhidos:
            for tabela, coluna in filtro.regras.items():
                for achada in acesso.tabelas.values():
                    if tabela in (achada.chave, filtros.TODAS) and coluna in achada.colunas:
                        _experimentar_coluna(acesso.conector, conexao, filtro, achada, coluna)


def _experimentar_coluna(conector, conexao, filtro, tabela, coluna):
    tipo = tabela.colunas[coluna]
    selecao = filtros.selecionar(tabela, [coluna], [filtros.condicao(coluna, tipo, filtro.valores)]).limit(0)
    try:
        if all(filtros.valor_serve(tipo, valor) for valor in filtro.valores):
            return conector.consultar(conexao, selecao.sql(dialect=conector.dialeto), 1)
    except conector.falhas:
        pass
    raise usuarios.ContaRecusada(
        f"Algum valor de {filtro.nome} não serve para {tabela.chave}.{coluna}. Confira.") from None
