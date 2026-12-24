"""Confere, num PostgreSQL temporario, as travas do banco do proprio Oraculo."""

import contextlib
import getpass
import hashlib
import io
import unittest
from unittest import mock

import psycopg

from app.nucleo import administradores, armazem, banco, empresas, usuarios
from scripts import preparar_banco, preparar_memoria
from scripts import usuarios as cadastro
from testes import postgres_temporario

BANCO_DE_TESTE = "oraculo_teste"
LEITOR_DO_CHAT = (BANCO_DE_TESTE, postgres_temporario.LEITOR, postgres_temporario.VARIAVEL)


def criar_conta(nome, empresa=1):
    """Uma conta comum, sem papel. Devolve a senha."""
    senha = "senha de uma conta comum"
    cadastro._executar("SELECT criar_conta(%s, %s, %s, false)",
                       (usuarios.nome_padrao(nome), usuarios.hash_da_senha(senha), empresa))
    return senha


class TestaMemoriaNoBanco(unittest.TestCase):
    """Cria um banco so para o teste e o remove no fim."""

    @classmethod
    def setUpClass(cls):
        postgres_temporario.usar(cls)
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
            (LEITOR_DO_CHAT, "SELECT * FROM lembrancas"),
        ):
            with self.subTest(sql=sql), self.assertRaises(psycopg.Error):
                with armazem.conectar(*conexao) as aberta:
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
                ("empresas", "lower(nome) = 'x'"), ("empresas", "criada_em > now()"), ("convites", "codigo_hash = 'x'"), ("convites", "id = 1"), ("convites", "usado_por = 'x'"),
                ("convites", "empresa_id = 1 AND expira_em > now()"), ("convites", "true ORDER BY expira_em DESC LIMIT 50"),
                ("filtros_da_pessoa", "usuario = 'x'"), ("filtros_da_pessoa", "usuario = 'x' AND removido_em IS NULL"),
                ("administradores", "email = 'x'"), ("administradores", "email ILIKE '%abc%'"), ("empresas", "nome ILIKE '%abc%'"),
                ("usuarios", "nome ILIKE '%abc%' OR apelido ILIKE '%abc%'"), ("convites", "usado_por ILIKE '%abc%'"),
                ("lembrancas", "texto ILIKE '%abc%' OR usuario ILIKE '%abc%'"), ("filtros_da_pessoa", "usuario ILIKE '%abc%' OR nome ILIKE '%abc%'"),
                ("lembrancas", "true ORDER BY criada_em DESC, id DESC LIMIT 50"), ("conexoes", "true ORDER BY conectada_em DESC, id DESC LIMIT 50"),
                ("inteligencias", "empresa_id = 1"), ("inteligencias", "true ORDER BY conectada_em DESC, empresa_id DESC LIMIT 50"),
                ("conexoes", "empresa_id = 1 AND desconectada_em IS NULL"), ("conexoes", "empresa_id = 1 ORDER BY id DESC LIMIT 1"),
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
                usuarios.cadastrar_com_convite(nome, ruim, convite)
        usuarios.cadastrar_com_convite("Bia@Exemplo.com", senha, convite)
        self.assertTrue(usuarios.conferir("bia@exemplo.com", senha))
        self.assertIsNone(usuarios.conferir("bia@exemplo.com", senha + "x"))
        with self.assertRaisesRegex(usuarios.ContaRecusada, "Convite"):
            usuarios.cadastrar_com_convite("caio@exemplo.com", senha, convite)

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
            with self.subTest(sql=sql), self.assertRaises(psycopg.Error):
                with armazem.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)

    def test_hash_de_um_jeito_antigo_e_trocado_no_primeiro_login(self):
        senha, sal = "senha antiga longa", b"0" * 16
        antigos = hashlib.sha256(senha.encode()).hexdigest(), f"{sal.hex()}${hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1).hex()}"
        for n, antigo in enumerate(antigos):
            conta, chefe = f"velha{n}@x.com", f"chefe{n}@x.com"
            cadastro._executar("INSERT INTO usuarios (nome, senha_hash) VALUES (%s, %s)", (conta, antigo))
            cadastro._executar("INSERT INTO administradores (email, senha_hash) VALUES (%s, %s)", (chefe, antigo))
            for modulo, nome in ((usuarios, conta), (administradores, chefe)):
                with self.subTest(nome=nome):
                    self.assertIsNone(modulo.conferir(nome, "errada"))
                    self.assertEqual(modulo.hash_guardado(nome), antigo)
                    novo = modulo.conferir(nome, senha)
                    self.assertTrue(novo.startswith("v2$"))
                    self.assertEqual((modulo.hash_guardado(nome), modulo.conferir(nome, senha)), (novo, novo))

    def test_conta_que_nao_existe_faz_a_mesma_conta_de_hash(self):
        criar_conta("existe@x.com")
        for nome in ("existe@x.com", "nao-existe@x.com"):
            usuarios.conferir(nome, "aquecer")
            with self.subTest(nome=nome), mock.patch.object(usuarios, "_derivar", wraps=usuarios._derivar) as derivar:
                self.assertIsNone(usuarios.conferir(nome, "errada"))
                self.assertEqual([chamada.args[2] for chamada in derivar.call_args_list], [usuarios.VOLTAS])

    def test_unir_junta_conta_memoria_e_papeis(self):
        email = "luiz@exemplo.com"
        cadastro._executar("INSERT INTO usuarios (nome, senha_hash) VALUES ('luiz', %s)",
                           (usuarios.hash_da_senha("senha antiga longa"),))
        for dono in ("luiz", "luizh"):
            cadastro._executar("INSERT INTO lembrancas (usuario, tipo, texto) VALUES (%s, 'fato', %s)",
                               (dono, f"de {dono}"))
            cadastro.permitir("empresa", dono)
        cadastro.unir("luiz", email)
        cadastro.unir("luizh", email)
        self.assertTrue(usuarios.conferir(email, "senha antiga longa"))  # a senha continua
        self.assertIsNone(usuarios.hash_guardado("luiz"))
        self.assertEqual(usuarios.apelido(email), "Luiz")
        with mock.patch.object(armazem, "dono", return_value=email):
            self.assertEqual(sorted(i.texto for i in armazem.listar()), ["de luiz", "de luizh"])
            self.assertEqual(armazem.papeis(), ["empresa"])  # uma vez so
        self.assertEqual([p for p in cadastro.listar_papeis() if p[0] == email], [(email, "empresa")])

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
                usuarios.cadastrar_com_convite(nome, "uma senha bem longa", convite)
        usuarios.cadastrar_com_convite("eva@exemplo.com", "uma senha bem longa", convite)  # convite nao gasto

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
        cadastro.permitir("empresa", "lia@exemplo.com")
        with mock.patch.object(armazem, "dono", return_value="lia@exemplo.com"):
            armazem.mudar(novas=[("fato", "gosta de cafe")])
        self.assertEqual(usuarios.mudar_email("lia@exemplo.com", "Lia.Nova@Exemplo.com"),
                         "lia.nova@exemplo.com")
        self.assertIsNone(usuarios.hash_guardado("lia@exemplo.com"))
        with mock.patch.object(armazem, "dono", return_value="lia.nova@exemplo.com"):
            self.assertEqual([i.texto for i in armazem.listar()], ["gosta de cafe"])
            self.assertEqual(armazem.papeis(), ["empresa"])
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
            with self.subTest(sql=sql), self.assertRaises(psycopg.Error):
                with armazem.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)
        with self.assertRaises(psycopg.Error):  # o leitor do chat nem chama a funcao
            with armazem.conectar(*LEITOR_DO_CHAT) as aberta:
                aberta.execute("SELECT trocar_email('a', 'b')")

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
        self.assertIsNone(administradores.hash_guardado("super@exemplo.com"))
        senha = self._no_prompt("superusuario", "Super@exemplo.com", codigo=f" {codigo} ").split("Senha:")[1].split()[0]
        self.assertTrue(administradores.conferir("super@exemplo.com", senha))
        self.assertIsNone(usuarios.conferir("super@exemplo.com", senha))  # nao entra no chat
        with self.assertRaisesRegex(SystemExit, "superusuario EMAIL"):  # o caminho antigo nao existe mais
            self._no_prompt("permitir", "administrador", "super@exemplo.com", codigo=codigo)
        outra = self._no_prompt("superusuario", "super@exemplo.com", codigo=codigo).split("Senha:")[1].split()[0]
        self.assertIsNone(administradores.conferir("super@exemplo.com", senha))  # esqueceu a senha: gera outra
        with self.assertRaisesRegex(SystemExit, "não confere"):
            self._no_prompt("tirar-superusuario", "super@exemplo.com", codigo="errado")
        self._no_prompt("tirar-superusuario", "super@exemplo.com", codigo=codigo)
        self.assertIsNone(administradores.conferir("super@exemplo.com", outra))
        novo = self._no_prompt("codigo", codigo=codigo).split()[3]
        with self.assertRaisesRegex(SystemExit, "não confere"):
            cadastro.exigir_codigo(codigo)
        cadastro.exigir_codigo(novo)

    def test_um_e_mail_nunca_e_administrador_e_conta_do_chat(self):
        criar_conta("dois@exemplo.com")
        with mock.patch.object(cadastro, "exigir_codigo"):
            cadastro.criar_superusuario("chefia@exemplo.com", "")
            with self.assertRaisesRegex(usuarios.ContaRecusada, "tem conta no chat"):
                cadastro.criar_superusuario("dois@exemplo.com", "")
        with self.assertRaisesRegex(usuarios.ContaRecusada, "administrador"):
            cadastro.criar("chefia@exemplo.com", "Empresa de teste")
        with self.assertRaisesRegex(SystemExit, "administrador"):
            cadastro.unir("dois@exemplo.com", "chefia@exemplo.com")
        with self.assertRaisesRegex(usuarios.ContaRecusada, "já tem conta"):
            usuarios.mudar_email("dois@exemplo.com", "chefia@exemplo.com")
        with self.assertRaisesRegex(usuarios.ContaRecusada, "já tem conta"):
            usuarios.cadastrar_com_convite("chefia@exemplo.com", "uma senha bem longa", cadastro.convidar("Empresa de teste"))
        self.assertFalse(cadastro.vincular("chefia@exemplo.com"))

    def test_conta_criada_no_pc_e_de_uma_empresa_so_dela_e_sem_banco(self):
        for comando in (("criar", "loja@exemplo.com"), ("convite",)):  # sem dizer a empresa, nao adivinha
            with self.subTest(comando=comando), self.assertRaises(SystemExit):
                self._no_prompt(*comando)
        with self.assertRaisesRegex(SystemExit, "Não achei"):
            self._no_prompt("convite", "999")
        self._no_prompt("criar", "loja@exemplo.com", "Loja", "Nova")
        self.assertFalse(self.pediu_codigo)
        usuarios.cadastrar_com_convite("socia@exemplo.com", "uma senha bem longa", cadastro.convidar("loja nova"))
        for email in ("loja@exemplo.com", "socia@exemplo.com"):
            with self.subTest(email=email), armazem.como(email):
                self.assertEqual((armazem.papeis(), empresas.atual().nome), (["empresa"], "Loja Nova"))
                acesso = empresas.acesso()
                self.assertEqual((acesso.tabelas, acesso.bloqueio, acesso.conectado), ({}, empresas.SEM_BANCO, False))
                for ler in (lambda: banco.consultar("SELECT 1"), lambda: acesso.estrutura):  # nunca o banco de outro
                    with banco.usar(acesso), self.assertRaisesRegex(banco.ErroBanco, "ainda não conectou"):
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
            "INSERT INTO papeis (usuario, papel) VALUES ('ana@exemplo.com', 'empresa')",
            "INSERT INTO administradores (email, senha_hash) VALUES ('ana@exemplo.com', 'x')", "DELETE FROM administradores",
            "UPDATE administradores SET desativado_em = NULL", "SELECT apagar_conta('ana@exemplo.com')",
            "SELECT mudar_papel_empresa('ana@exemplo.com', true)",
            "DELETE FROM usuarios",
        ):
            with self.subTest(sql=sql), self.assertRaises(psycopg.Error):
                with armazem.conectar(BANCO_DE_TESTE, armazem.USUARIO, armazem.SENHA) as aberta:
                    aberta.execute(sql)
        self.assertTrue(cadastro.remover("ana@exemplo.com"))
        self.assertIsNone(usuarios.conferir("ana@exemplo.com", senha))

if __name__ == "__main__":
    unittest.main()
