"""Confere, no PostgreSQL de verdade, que o chat so le o que pode.

Precisa do PostgreSQL ligado e do banco "loja"; sem isso, os testes sao pulados.
"""

import contextlib
import getpass
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.nucleo import administracao, armazem, banco, empresas, usuarios
from scripts import preparar_banco, preparar_memoria
from scripts import usuarios as cadastro

BANCO_DE_TESTE = "oraculo_teste"


def criar_conta(nome, empresa=1):
    """Uma conta comum, sem papel. Devolve a senha."""
    senha = "senha de uma conta comum"
    cadastro._executar("SELECT criar_conta(%s, %s, %s, false)",
                       (usuarios.nome_padrao(nome), usuarios.hash_da_senha(senha), empresa))
    return senha


class TestaSeguranca(unittest.TestCase):
    def setUp(self):
        troca = mock.patch.object(banco, "NOME_BANCO", "loja")
        troca.start()
        self.addCleanup(troca.stop)
        acesso = mock.patch.object(banco, "acesso_atual", lambda: banco.Acesso(banco.NOME_BANCO))
        acesso.start()
        self.addCleanup(acesso.stop)
        try:
            banco.listar_tabelas()
        except banco.ErroBanco:
            self.skipTest("PostgreSQL desligado")

    def test_le(self):
        self.assertEqual(banco.consultar("SELECT count(*) FROM produtos")[1], [(5,)])

    def test_nao_altera_nem_roda_dois_comandos(self):
        for sql in (
            "DELETE FROM vendas",
            "DROP TABLE produtos",
            "SET statement_timeout = 0; SELECT 1",
        ):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                banco.consultar(sql)
            # a trava tem de ser do PostgreSQL, nao so da forma como o chat executa
            with self.subTest(direto=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar() as conexao:
                    conexao.execute(sql, prepare=True)

    def test_nem_o_chat_nem_um_usuario_de_alteracao_mexem_nos_dados_da_empresa(self):
        with preparar_banco.conectar_admin("postgres") as conexao:
            self.assertIsNone(conexao.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = 'chat_admin'").fetchone())
        for sql in ("UPDATE produtos SET preco = 1", "INSERT INTO produtos (id) VALUES (99)",
                    "CREATE TABLE outra (a int)"):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                banco.consultar(sql)

    def test_traz_no_maximo_o_limite_e_avisa(self):
        colunas, linhas, cortado = banco.consultar(
            "SELECT n, n FROM generate_series(1, 1000) AS n;  -- muitas linhas")
        self.assertEqual((len(colunas), len(linhas), cortado), (2, banco.MAXIMO_DE_LINHAS, True))

    def test_conta_as_tabelas_pelo_catalogo(self):
        with mock.patch.object(banco, "NOME_BANCO", "homologacao"):
            self.assertIn("information_schema", banco.descrever_tabelas([banco.CATALOGO]))
            contagem = banco.consultar(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
            )[1][0][0]
            self.assertEqual(contagem, len(banco.listar_tabelas()))

    def test_so_fica_de_fora_o_que_esta_na_lista_de_bloqueadas(self):
        self.addCleanup(preparar_banco.liberar_leitura, "loja")  # roda por ultimo
        with tempfile.TemporaryDirectory() as pasta:
            lista = Path(pasta) / "lista.txt"
            lista.write_text("# titulo\n\n# produtos\n vendas  # nota\n", encoding="utf-8-sig")
            with mock.patch.object(preparar_banco, "BLOQUEADAS", lista):
                self.assertEqual(preparar_banco.ler_bloqueadas(), {"vendas"})
                preparar_banco.liberar_leitura("loja")
        self.assertEqual(banco.listar_tabelas(), ["produtos"])
        with self.assertRaises(banco.ERRO_DE_CONSULTA):
            banco.consultar("SELECT count(*) FROM vendas")

    def test_asterisco_traz_so_as_colunas_liberadas(self):
        with mock.patch.object(banco, "NOME_BANCO", "homologacao"):
            if "accounts_usuario" not in banco.listar_tabelas():
                self.skipTest("accounts_usuario está fora da lista de tabelas")
            for sql in (  # LIMIT 0: so os nomes das colunas, sem ler nenhuma linha
                "SELECT * FROM accounts_usuario LIMIT 0",
                "SELECT u.* FROM public.accounts_usuario u LIMIT 0",
                "SELECT u.*, count(*) FROM accounts_usuario AS u GROUP BY u.id LIMIT 0",
                "WITH x AS (SELECT * FROM accounts_usuario) SELECT x.* FROM x LIMIT 0",
            ):
                with self.subTest(sql=sql):
                    colunas = banco.consultar(sql)[0]
                    self.assertIn("email", colunas)
                    self.assertNotIn("password", colunas)

    def test_nao_le_senhas_nem_tokens_do_banco_real(self):
        with mock.patch.object(banco, "NOME_BANCO", "homologacao"):
            for sql in (
                "SELECT password FROM accounts_usuario LIMIT 1",
                "SELECT *, password FROM accounts_usuario LIMIT 1",
                "SELECT u.password FROM public.accounts_usuario u LIMIT 1",
                "SELECT key FROM authtoken_token LIMIT 1",
                "SELECT api_key FROM chatbot_chatconfigcliente LIMIT 1",
            ):
                with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                    banco.consultar(sql)


class TestaMemoriaNoBanco(unittest.TestCase):
    """Cria um banco so para o teste e o remove no fim."""

    @classmethod
    def setUpClass(cls):
        try:
            banco.conectar("postgres").close()
        except banco.ErroBanco:
            raise unittest.SkipTest("PostgreSQL desligado")
        with contextlib.redirect_stdout(io.StringIO()):
            preparar_memoria.main(BANCO_DE_TESTE)
        cls.addClassCleanup(cls._remover)

    @staticmethod
    def _remover():
        armazem.fechar_conexoes()
        with preparar_banco.conectar_admin("postgres") as conexao:
            conexao.execute(f"DROP DATABASE {BANCO_DE_TESTE}")

    def setUp(self):
        troca = mock.patch.object(armazem, "NOME_BANCO", BANCO_DE_TESTE)
        troca.start()
        self.addCleanup(troca.stop)

    def test_esquece_sem_apagar_e_separa_por_dono(self):
        armazem.mudar(novas=[("fato", "Mora em Natal")])
        armazem.mudar(esquecer=[item.id for item in armazem.listar()])
        self.assertEqual(armazem.listar(), [])
        self.assertEqual([i.texto for i in armazem.listar(historico=True)], ["Mora em Natal"])
        with mock.patch.object(armazem, "dono", return_value="outra pessoa"):
            self.assertEqual(armazem.listar(historico=True), [])

    def test_o_app_nao_apaga_nem_reescreve_e_o_chat_nao_le(self):
        app = (BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA)
        for conexao, sql in (
            (app, "DELETE FROM lembrancas"),
            (app, "UPDATE lembrancas SET texto = 'x'"),
            ((BANCO_DE_TESTE,), "SELECT * FROM lembrancas"),
        ):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar(*conexao) as aberta:
                    aberta.execute(sql)

    def test_reaproveita_a_conexao_e_se_recupera_se_o_banco_reiniciar(self):
        def numero():
            with armazem.conexao() as aberta:
                return aberta.info.backend_pid

        primeira = numero()
        self.assertEqual(numero(), primeira)
        with preparar_banco.conectar_admin("postgres") as conexao:
            conexao.execute("SELECT pg_terminate_backend(%s, 2000)", (primeira,))
        self.assertNotEqual(numero(), primeira)

    def test_erro_no_meio_nao_grava_nada(self):
        with self.assertRaises(ZeroDivisionError), armazem.conexao() as aberta:
            aberta.execute("INSERT INTO lembrancas (usuario, tipo, texto) VALUES ('ana', 'fato', 'pela metade')")
            raise ZeroDivisionError
        with mock.patch.object(armazem, "dono", return_value="ana"):
            self.assertEqual(armazem.listar(historico=True), [])

    def test_toda_tabela_tem_chave_e_indice_em_cada_ligacao_e_busca(self):
        sem_chave = cadastro._executar(
            "SELECT c.relname FROM pg_class c WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace "
            "AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = c.oid AND i.indisprimary)")
        ligacao_sem_indice = cadastro._executar(
            "SELECT c.conrelid::regclass::text, c.conname FROM pg_constraint c WHERE c.contype = 'f' "
            "AND c.connamespace = 'public'::regnamespace AND NOT EXISTS (SELECT 1 FROM pg_index i "
            "WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1] AND i.indpred IS NULL)")
        self.assertEqual((sem_chave, ligacao_sem_indice), ([], []))
        with preparar_banco.conectar_admin(BANCO_DE_TESTE) as conexao:
            conexao.execute("SET enable_seqscan = off")  # com poucas linhas ele leria tudo, mesmo com indice
            for tabela, busca in (
                ("usuarios", "nome = 'x'"), ("usuarios", "empresa_id = 1 ORDER BY nome"),
                ("usuarios", "lower(usuario_windows) = 'x'"), ("usuarios", "senha_gerada_por = 'x'"),
                ("papeis", "lower(usuario) = 'x' AND revogado_em IS NULL"), ("lembrancas", "lower(usuario) = 'x'"),
                ("lembrancas", "usuario = 'x' ORDER BY id"), ("lembrancas", "usuario = 'x' AND esquecida_em IS NULL"),
                ("empresas", "lower(nome) = 'x'"), ("convites", "codigo_hash = 'x'"), ("convites", "usado_por = 'x'"),
                ("convites", "empresa_id = 1 AND expira_em > now()"), ("convites", "true ORDER BY expira_em DESC LIMIT 50"),
                ("filtros_da_pessoa", "usuario = 'x'"), ("filtros_da_pessoa", "usuario = 'x' AND removido_em IS NULL"),
                ("regras_de_filtro", "empresa_id = 1 AND nome = 'x' AND removida_em IS NULL"),
            ):
                plano = str(conexao.execute(f"EXPLAIN SELECT * FROM {tabela} WHERE {busca}").fetchall())
                with self.subTest(tabela=tabela, busca=busca):
                    self.assertNotIn("Seq Scan", plano)

    def test_convite_cria_uma_conta_so(self):
        convite = cadastro.convidar("Empresa de teste")
        senha = "uma senha bem longa"
        for nome, ruim in (("bia@exemplo.com", "curta"), ("bia", senha), ("a@b", senha),
                           ("bia@exemplo.com", "minha bia querida")):
            with self.subTest(nome=nome, senha=ruim), self.assertRaises(usuarios.ContaRecusada):
                usuarios.cadastrar(nome, ruim, convite)
        usuarios.cadastrar("Bia@Exemplo.com", senha, convite)
        self.assertTrue(usuarios.conferir("bia@exemplo.com", senha))
        self.assertIsNone(usuarios.conferir("bia@exemplo.com", senha + "x"))
        with self.assertRaisesRegex(usuarios.ContaRecusada, "Convite"):
            usuarios.cadastrar("caio@exemplo.com", senha, convite)

    def test_a_pessoa_troca_a_propria_senha(self):
        antiga = criar_conta("Fabio@exemplo.com")
        with self.assertRaisesRegex(usuarios.ContaRecusada, "atual"):
            usuarios.trocar_senha("fabio@exemplo.com", "errada", "uma senha bem longa")
        usuarios.trocar_senha("fabio@exemplo.com", antiga, "uma senha bem longa")
        self.assertIsNone(usuarios.conferir("fabio@exemplo.com", antiga))
        self.assertTrue(usuarios.conferir("fabio@exemplo.com", "uma senha bem longa"))

    def test_conta_antiga_sem_e_mail_continua_trocando_a_senha(self):
        cadastro._executar("INSERT INTO usuarios (nome, senha_hash) VALUES ('camila', %s)",
                           (usuarios.hash_da_senha("senha antiga longa"),))
        usuarios.trocar_senha("camila", "senha antiga longa", "uma senha bem longa")
        self.assertTrue(usuarios.conferir("camila", "uma senha bem longa"))
        with self.assertRaises(usuarios.ContaRecusada):  # a regra de nome nao vale para ela...
            cadastro.criar("camila")  # ...mas conta nova exige e-mail

    def test_a_pessoa_muda_o_proprio_nome_e_so_isso(self):
        criar_conta("gabi@exemplo.com")
        self.assertEqual(usuarios.mudar_apelido("gabi@exemplo.com", "  Gabi   Souza "), "Gabi Souza")
        self.assertEqual(usuarios.apelido("gabi@exemplo.com"), "Gabi Souza")
        for vazio in ("", "   ", "x" * 41):
            with self.subTest(vazio=len(vazio)), self.assertRaises(usuarios.ContaRecusada):
                usuarios.mudar_apelido("gabi@exemplo.com", vazio)
        for sql in ("UPDATE usuarios SET nome = 'outro'", "UPDATE usuarios SET usuario_windows = 'x'"):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)

    def test_unir_junta_conta_memoria_e_papeis(self):
        email = "luiz@exemplo.com"
        cadastro._executar("INSERT INTO usuarios (nome, senha_hash) VALUES ('luiz', %s)",
                           (usuarios.hash_da_senha("senha antiga longa"),))
        for dono in ("luiz", "luizh"):
            cadastro._executar("INSERT INTO lembrancas (usuario, tipo, texto) VALUES (%s, 'fato', %s)",
                               (dono, f"de {dono}"))
            cadastro.permitir("administrador", dono)
        cadastro.unir("luiz", email)
        cadastro.unir("luizh", email)
        self.assertTrue(usuarios.conferir(email, "senha antiga longa"))  # a senha continua
        self.assertIsNone(usuarios.hash_guardado("luiz"))
        self.assertEqual(usuarios.apelido(email), "Luiz")
        with mock.patch.object(armazem, "dono", return_value=email):
            self.assertEqual(sorted(i.texto for i in armazem.listar()), ["de luiz", "de luizh"])
            self.assertEqual(armazem.papeis(), ["administrador"])  # uma vez so
        self.assertEqual([p for p in cadastro.listar_papeis() if p[0] == email], [(email, "administrador")])

    def test_unir_recusa_duas_contas_e_conta_que_nao_existe(self):
        criar_conta("ana1@exemplo.com")
        criar_conta("ana2@exemplo.com")
        for antigo, novo in (("ana1@exemplo.com", "ana2@exemplo.com"), ("sumida", "ninguem@exemplo.com")):
            with self.subTest(antigo=antigo), self.assertRaises(SystemExit):
                cadastro.unir(antigo, novo)

    def test_o_terminal_segue_a_conta_vinculada(self):
        criar_conta("vera@exemplo.com")
        with mock.patch.dict(armazem._contas_do_windows, clear=True):
            self.assertEqual(armazem.dono(), getpass.getuser())  # sem vinculo, o Windows
        self.assertTrue(cadastro.vincular("vera@exemplo.com"))
        self.assertFalse(cadastro.vincular("sumida@exemplo.com"))  # nao desfaz o que existe
        with mock.patch.dict(armazem._contas_do_windows, clear=True):
            self.assertEqual(armazem.dono(), "vera@exemplo.com")

    def test_nao_toma_o_nome_de_quem_ja_existe(self):
        criar_conta("Duda@exemplo.com")
        cadastro.remover("duda@exemplo.com")
        with mock.patch.object(armazem, "dono", return_value="dono@exemplo.com"):
            armazem.mudar(novas=[("fato", "de quem usa o terminal")])
        convite = cadastro.convidar("Empresa de teste")
        for nome in ("duda@exemplo.com", "dono@exemplo.com"):
            with self.subTest(nome=nome), self.assertRaisesRegex(usuarios.ContaRecusada, "já tem conta"):
                usuarios.cadastrar(nome, "uma senha bem longa", convite)
        usuarios.cadastrar("eva@exemplo.com", "uma senha bem longa", convite)  # convite nao gasto

    def test_o_oraculo_descobre_quem_fala_olhando_o_proprio_banco(self):
        criar_conta("rui@exemplo.com")
        usuarios.mudar_apelido("rui@exemplo.com", "Rui")
        with mock.patch.object(armazem, "dono", return_value="rui@exemplo.com"):
            self.assertEqual(armazem.conta(), ("rui@exemplo.com", "Rui"))
        cadastro.remover("rui@exemplo.com")
        with mock.patch.object(armazem, "dono", return_value="rui@exemplo.com"):
            self.assertIsNone(armazem.conta())  # conta removida nao conta
        with mock.patch.object(armazem, "dono", return_value="sem-conta"):
            self.assertIsNone(armazem.conta())

    def test_mudar_o_email_leva_memoria_e_papeis_junto_sem_apagar(self):
        criar_conta("lia@exemplo.com")
        cadastro.permitir("administrador", "lia@exemplo.com")
        with mock.patch.object(armazem, "dono", return_value="lia@exemplo.com"):
            armazem.mudar(novas=[("fato", "gosta de cafe")])
        self.assertEqual(usuarios.mudar_email("lia@exemplo.com", "Lia.Nova@Exemplo.com"),
                         "lia.nova@exemplo.com")
        self.assertIsNone(usuarios.hash_guardado("lia@exemplo.com"))
        with mock.patch.object(armazem, "dono", return_value="lia.nova@exemplo.com"):
            self.assertEqual([i.texto for i in armazem.listar()], ["gosta de cafe"])
            self.assertEqual(armazem.papeis(), ["administrador"])
        with mock.patch.object(armazem, "dono", return_value="lia@exemplo.com"):
            self.assertEqual(armazem.listar(), [])  # nada ficou no nome antigo

    def test_mudar_o_email_recusa_o_que_nao_pode(self):
        criar_conta("mel@exemplo.com")
        criar_conta("noa@exemplo.com")
        for antigo, novo, motivo in (
            ("mel@exemplo.com", "noa@exemplo.com", "já tem conta"),   # outra conta
            ("mel@exemplo.com", "sem-arroba", "e-mail"),               # formato
            ("sumida@exemplo.com", "nova@exemplo.com", "Não existe"),  # conta que nao existe
        ):
            with self.subTest(novo=novo), self.assertRaisesRegex(usuarios.ContaRecusada, motivo):
                usuarios.mudar_email(antigo, novo)
        self.assertIsNotNone(usuarios.hash_guardado("mel@exemplo.com"))  # nada mudou

    def test_so_a_funcao_do_banco_renomeia_e_ela_nao_e_de_todos(self):
        for sql in ("UPDATE usuarios SET nome = 'x@y.com'", "UPDATE papeis SET papel = 'x'",
                    "UPDATE lembrancas SET usuario = 'x'"):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)
        with self.assertRaises(banco.ERRO_DE_CONSULTA):  # o leitor do chat nem chama a funcao
            with banco.conectar(BANCO_DE_TESTE) as aberta:
                aberta.execute("SELECT trocar_email('a', 'b')")

    def test_administrador_redefine_a_senha_de_outro(self):
        antiga = criar_conta("ivo@exemplo.com")
        usuarios.redefinir_senha("ivo@exemplo.com", "nova senha bem longa")
        self.assertIsNone(usuarios.conferir("ivo@exemplo.com", antiga))
        self.assertTrue(usuarios.conferir("ivo@exemplo.com", "nova senha bem longa"))
        with self.assertRaises(usuarios.ContaRecusada):
            usuarios.redefinir_senha("sumida@exemplo.com", "nova senha bem longa")

    def test_a_administracao_mostra_tudo_sem_senha_nem_codigo_de_convite(self):
        senha = criar_conta("Olga@exemplo.com")
        cadastro.permitir("administrador", "olga@exemplo.com")
        cadastro.revogar("administrador", "olga@exemplo.com")
        cadastro.permitir("administrador", "olga@exemplo.com")
        criar_conta("paulo@exemplo.com")
        cadastro.remover("paulo@exemplo.com")
        with mock.patch.object(armazem, "dono", return_value="olga@exemplo.com"):
            armazem.mudar(novas=[("fato", "gosta de chá"), ("jeito", "respostas curtas")])
            armazem.mudar(esquecer=[armazem.listar()[0].id])
        codigo = cadastro.convidar("Empresa de teste")
        contas = {conta["usuario"]: conta for conta in administracao.contas()}
        olga, paulo = contas["olga@exemplo.com"], contas["paulo@exemplo.com"]
        self.assertEqual((olga["papeis"], olga["memorias"], olga["esquecidas"], olga["desativada_em"]),
                         (["administrador"], 1, 1, None))
        self.assertIsNotNone(paulo["desativada_em"])
        self.assertEqual(list(contas)[-1], "paulo@exemplo.com")  # desativadas no fim
        self.assertEqual([p["revogado_em"] is None for p in administracao.historico_dos_papeis("olga@exemplo.com")],
                         [False, True])
        memoria = administracao.memoria_completa("olga@exemplo.com")
        self.assertEqual([(m["texto"], m["esquecida_em"] is None) for m in memoria],
                         [("respostas curtas", True), ("gosta de chá", False)])  # a mais nova primeiro
        self.assertEqual(administracao.convites()[0]["situacao"], "valido")
        tudo = str([administracao.contas(), administracao.convites()])
        for segredo in (usuarios.hash_guardado("olga@exemplo.com"), usuarios.hash_do_convite(codigo), senha):
            self.assertNotIn(segredo, tudo)

    def test_apagar_conta_tira_tudo_dela_e_so_dela(self):
        criar_conta("quim@exemplo.com")
        criar_conta("rita@exemplo.com")
        codigo = cadastro.convidar("Empresa de teste")
        usuarios.cadastrar("sara@exemplo.com", "uma senha bem longa", codigo)
        for dono in ("quim@exemplo.com", "rita@exemplo.com", "sara@exemplo.com"):
            with mock.patch.object(armazem, "dono", return_value=dono):
                armazem.mudar(novas=[("fato", f"de {dono}")])
        with mock.patch.object(armazem, "dono", return_value="quim@exemplo.com"):
            armazem.mudar(esquecer=[armazem.listar()[0].id])  # as esquecidas tambem vao
        cadastro.permitir("administrador", "quim@exemplo.com")
        cadastro.revogar("administrador", "quim@exemplo.com")
        usuarios.apagar_conta("quim@exemplo.com")
        usuarios.apagar_conta("sara@exemplo.com")
        contas = [conta["usuario"] for conta in administracao.contas()]
        self.assertNotIn("quim@exemplo.com", contas)
        self.assertEqual(administracao.memoria_completa("quim@exemplo.com"), [])
        self.assertEqual(administracao.historico_dos_papeis("quim@exemplo.com"), [])
        self.assertEqual([c["usado_por"] for c in administracao.convites() if c["situacao"] == "usado"], [None])
        self.assertEqual([m["texto"] for m in administracao.memoria_completa("rita@exemplo.com")],
                         ["de rita@exemplo.com"])  # a outra conta fica inteira
        with self.assertRaises(usuarios.ContaRecusada):
            usuarios.apagar_conta("quim@exemplo.com")
        with self.assertRaises(banco.ERRO_DE_CONSULTA):  # o leitor do chat nem chama a funcao
            with banco.conectar(BANCO_DE_TESTE) as aberta:
                aberta.execute("SELECT apagar_conta('rita@exemplo.com')")

    def _no_prompt(self, *argumentos, codigo=""):
        """Roda o usuarios.bat com o codigo digitado; devolve o que apareceu na tela."""
        saida = io.StringIO()
        with mock.patch.object(cadastro.getpass, "getpass", return_value=codigo) as pedido, \
                contextlib.redirect_stdout(saida):
            cadastro.main(list(argumentos))
        self.pediu_codigo = pedido.called
        return saida.getvalue()

    def test_superusuario_so_com_o_codigo_e_sem_atalhos(self):
        cadastro._executar("DELETE FROM codigo_do_superusuario")
        with self.assertRaisesRegex(SystemExit, "usuarios.bat codigo"):  # sem codigo criado, ninguem vira
            self._no_prompt("superusuario", "super@exemplo.com")
        codigo = self._no_prompt("codigo").split()[3]
        self.assertGreater(len(codigo), 30)
        self.assertNotIn(codigo, str(cadastro._executar("SELECT * FROM codigo_do_superusuario")))
        for errado in ("", "errado", codigo[:-1]):
            for comando in (("superusuario", "super@exemplo.com"), ("codigo",)):
                with self.subTest(comando=comando, errado=errado), self.assertRaisesRegex(SystemExit, "não confere"):
                    self._no_prompt(*comando, codigo=errado)
        self.assertFalse(cadastro.e_superusuario("super@exemplo.com"))
        self.assertIsNone(usuarios.hash_guardado("super@exemplo.com"))
        senha = self._no_prompt("superusuario", "Super@exemplo.com", codigo=f" {codigo} ").split("Senha:")[1].split()[0]
        self.assertTrue(usuarios.conferir("super@exemplo.com", senha))
        self.assertTrue(cadastro.e_superusuario("super@exemplo.com"))
        criar_conta("comum@exemplo.com")
        for atalho in (("criar", "super@exemplo.com"), ("unir", "super@exemplo.com", "outro@exemplo.com"),
                       ("unir", "alguem", "super@exemplo.com"), ("vincular", "super@exemplo.com"),
                       ("remover", "super@exemplo.com"), ("revogar", "administrador", "super@exemplo.com")):
            with self.subTest(atalho=atalho), self.assertRaisesRegex(SystemExit, "não confere"):
                self._no_prompt(*atalho, codigo="errado")
        with self.assertRaisesRegex(SystemExit, "superusuario EMAIL"):  # o caminho antigo nao existe mais
            self._no_prompt("permitir", "administrador", "comum@exemplo.com", codigo=codigo)
        self.assertTrue(usuarios.conferir("super@exemplo.com", senha))
        self._no_prompt("superusuario", "comum@exemplo.com", codigo=codigo)
        self.assertTrue(usuarios.conferir("comum@exemplo.com", "senha de uma conta comum"))  # promover nao muda a senha
        novo = self._no_prompt("codigo", codigo=codigo).split()[3]
        with self.assertRaisesRegex(SystemExit, "não confere"):
            cadastro.exigir_codigo(codigo)
        cadastro.exigir_codigo(novo)

    def test_conta_criada_no_pc_e_de_uma_empresa_so_dela_e_sem_banco(self):
        for comando in (("criar", "loja@exemplo.com"), ("convite",)):  # sem dizer a empresa, nao adivinha
            with self.subTest(comando=comando), self.assertRaises(SystemExit):
                self._no_prompt(*comando)
        with self.assertRaisesRegex(SystemExit, "Não achei"):
            self._no_prompt("convite", "999")
        self._no_prompt("criar", "loja@exemplo.com", "Loja", "Nova")
        self.assertFalse(self.pediu_codigo)
        usuarios.cadastrar("socia@exemplo.com", "uma senha bem longa", cadastro.convidar("loja nova"))
        for email in ("loja@exemplo.com", "socia@exemplo.com"):
            with self.subTest(email=email), armazem.como(email):
                self.assertEqual((armazem.papeis(), empresas.atual().nome), (["empresa"], "Loja Nova"))
                acesso = empresas.acesso()
                self.assertEqual((acesso.colunas, acesso.bloqueio), ({}, empresas.SEM_BANCO))
                for ler in (lambda: acesso.buscar("SELECT 1"), lambda: acesso.existentes, lambda: acesso.ligacoes):
                    with self.assertRaisesRegex(banco.ErroBanco, "ainda não tem um banco"):  # nunca o da casa
                        ler()
        antes = usuarios.hash_guardado("loja@exemplo.com")
        self._no_prompt("criar", "loja@exemplo.com")  # ja existe: so troca a senha
        self.assertNotEqual(usuarios.hash_guardado("loja@exemplo.com"), antes)

    def test_o_app_nao_cria_convite_nem_apaga_ou_reativa_usuario(self):
        senha = criar_conta("Ana@exemplo.com")
        self.assertTrue(usuarios.conferir("ana@exemplo.com", senha))
        for sql in (
            "INSERT INTO convites (codigo_hash, expira_em) VALUES ('x', now())", "UPDATE convites SET usado_em = NULL",
            "INSERT INTO usuarios (nome, senha_hash) VALUES ('x@y.com', 'x')", "SELECT * FROM codigo_do_superusuario",
            "SELECT criar_conta('x@y.com', 'x', 1, true)", "INSERT INTO empresas (nome) VALUES ('x')",
            "UPDATE usuarios SET desativado_em = NULL",
            "INSERT INTO papeis (usuario, papel) VALUES ('ana@exemplo.com', 'administrador')",
            "DELETE FROM usuarios",
        ):
            with self.subTest(sql=sql), self.assertRaises(banco.ERRO_DE_CONSULTA):
                with banco.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)
        self.assertTrue(cadastro.remover("ana@exemplo.com"))
        self.assertIsNone(usuarios.conferir("ana@exemplo.com", senha))

if __name__ == "__main__":
    unittest.main()
