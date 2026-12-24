"""Cria o banco "oraculo": empresas, contas, o que o assistente aprende e os filtros.

Liga ou cria o PostgreSQL do Oraculo, se precisar. Pode rodar de novo: nada e apagado
(so apagam as funcoes admin_apagar, do administrador, e apagar_subconta, da conta Empresa).
Para rodar:  .venv\\Scripts\\python -m scripts.preparar_memoria
"""

from psycopg import sql

from app.nucleo import armazem
from scripts import preparar_banco as preparo

ESTRUTURA = """
CREATE EXTENSION IF NOT EXISTS pg_trgm; -- indices para a busca por pedaco de texto da administracao
CREATE TABLE IF NOT EXISTS lembrancas (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario      text NOT NULL,
    tipo         text NOT NULL CHECK (tipo IN ('fato', 'jeito')),
    texto        text NOT NULL,
    criada_em    timestamptz NOT NULL DEFAULT now(),
    esquecida_em timestamptz
);
CREATE INDEX IF NOT EXISTS lembrancas_ativas
    ON lembrancas (usuario, id) WHERE esquecida_em IS NULL;
CREATE TABLE IF NOT EXISTS usuarios (
    nome          text PRIMARY KEY,
    senha_hash    text NOT NULL,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    desativado_em timestamptz
);
-- apelido: como o Oraculo chama a pessoa; usuario_windows: a conta que o terminal usa
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS apelido text;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS usuario_windows text;
CREATE UNIQUE INDEX IF NOT EXISTS usuarios_do_windows
    ON usuarios (lower(usuario_windows)) WHERE usuario_windows IS NOT NULL;
-- quem administra o Oraculo inteiro: login so da pagina /admin, nunca do chat
CREATE TABLE IF NOT EXISTS administradores (
    email         text PRIMARY KEY,
    senha_hash    text NOT NULL,
    nome          text,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    desativado_em timestamptz
);
-- um e-mail nunca esta dos dois lados, por qualquer caminho que chegue
CREATE OR REPLACE FUNCTION recusar_login_repetido() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF TG_TABLE_NAME = 'usuarios' THEN
        IF EXISTS (SELECT 1 FROM administradores WHERE email = NEW.nome) THEN
            RAISE EXCEPTION 'e-mail de administrador' USING ERRCODE = 'unique_violation';
        END IF;
    ELSIF EXISTS (SELECT 1 FROM usuarios WHERE nome = NEW.email) THEN
        RAISE EXCEPTION 'e-mail de uma conta do chat' USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER login_de_um_lado_so BEFORE INSERT OR UPDATE OF nome ON usuarios
    FOR EACH ROW EXECUTE FUNCTION recusar_login_repetido();
CREATE OR REPLACE TRIGGER login_de_um_lado_so BEFORE INSERT OR UPDATE OF email ON administradores
    FOR EACH ROW EXECUTE FUNCTION recusar_login_repetido();
-- cada pessoa e de uma empresa
CREATE TABLE IF NOT EXISTS empresas (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome             text NOT NULL UNIQUE,
    criada_em        timestamptz NOT NULL DEFAULT now(),
    desativada_em    timestamptz
);
-- o banco que a empresa conectou, um por vez. Ao trocar ou desconectar, a senha e apagada
CREATE TABLE IF NOT EXISTS conexoes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id      bigint NOT NULL REFERENCES empresas (id),
    tipo            text NOT NULL,
    host            text NOT NULL,
    porta           integer NOT NULL,
    banco           text NOT NULL,
    usuario         text NOT NULL,
    senha_cifrada   text, -- veja app/nucleo/cofre.py
    certificado     text NOT NULL DEFAULT '',
    schemas         text[] NOT NULL,
    conectada_em    timestamptz NOT NULL DEFAULT now(),
    desconectada_em timestamptz,
    CHECK ((senha_cifrada IS NULL) = (desconectada_em IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS conexao_ativa ON conexoes (empresa_id) WHERE desconectada_em IS NULL;
-- a IA da nuvem da empresa. Sem linha aqui, ela usa a deste servidor
CREATE TABLE IF NOT EXISTS inteligencias (
    empresa_id    bigint PRIMARY KEY REFERENCES empresas (id),
    provedor      text NOT NULL,
    modelo        text NOT NULL,
    token_cifrado text NOT NULL, -- veja app/nucleo/cofre.py
    conectada_em  timestamptz NOT NULL DEFAULT now()
);
-- ve_tudo: todos os dados da empresa; senao, so o que os filtros da pessoa deixarem (ou nada)
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS empresa_id bigint REFERENCES empresas (id);
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS ve_tudo boolean NOT NULL DEFAULT false;
-- gerada pelo gestor: so serve para a pessoa entrar e criar a dela
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS senha_provisoria boolean NOT NULL DEFAULT false;
-- para a pessoa saber quem gerou a senha dela
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS senha_gerada_por text;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS senha_gerada_em timestamptz;
CREATE TABLE IF NOT EXISTS filtros_da_pessoa (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario     text NOT NULL,
    nome        text NOT NULL,
    valores     text[] NOT NULL,
    criado_em   timestamptz NOT NULL DEFAULT now(),
    removido_em timestamptz
);
-- {"schema.tabela" ou '*': coluna, ou null = tabela livre}. Sem regra nenhuma, o filtro bloqueia tudo
ALTER TABLE filtros_da_pessoa ADD COLUMN IF NOT EXISTS regras jsonb NOT NULL DEFAULT '{}';
CREATE UNIQUE INDEX IF NOT EXISTS filtros_ativos
    ON filtros_da_pessoa (usuario, nome) WHERE removido_em IS NULL;
-- troca o e-mail de uma conta junto com a memoria e os papeis dela, tudo ou nada; roda com
-- o poder do dono (postgres) porque o app nao pode mexer nessas colunas. Nao apaga nada.
CREATE OR REPLACE FUNCTION trocar_email(antigo text, novo text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE usuarios SET nome = novo WHERE nome = antigo AND desativado_em IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'conta nao encontrada';
    END IF;
    UPDATE lembrancas SET usuario = novo WHERE lower(usuario) = antigo;
    UPDATE papeis SET usuario = novo WHERE lower(usuario) = antigo;
    UPDATE convites SET usado_por = novo WHERE usado_por = antigo;
    UPDATE filtros_da_pessoa SET usuario = novo WHERE usuario = antigo;
    UPDATE usuarios SET senha_gerada_por = novo WHERE senha_gerada_por = antigo;
END $$;
REVOKE ALL ON FUNCTION trocar_email(text, text) FROM PUBLIC;
CREATE TABLE IF NOT EXISTS convites (
    codigo_hash text PRIMARY KEY,
    expira_em   timestamptz NOT NULL,
    usado_por   text,
    usado_em    timestamptz
);
ALTER TABLE convites ADD COLUMN IF NOT EXISTS empresa_id bigint REFERENCES empresas (id);
-- true: cria a conta Empresa (so o PC faz esse convite); false: a de um funcionario
ALTER TABLE convites ADD COLUMN IF NOT EXISTS para_empresa boolean NOT NULL DEFAULT false;
-- para a administracao dizer qual e, sem mostrar o hash
ALTER TABLE convites ADD COLUMN IF NOT EXISTS id bigint GENERATED ALWAYS AS IDENTITY;
-- quem tem o codigo cria superusuarios, so pelo PC. O app nao le esta tabela; aqui, so o hash
CREATE TABLE IF NOT EXISTS codigo_do_superusuario (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo_hash text NOT NULL,
    criado_em   timestamptz NOT NULL DEFAULT now(),
    trocado_em  timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS um_codigo_so ON codigo_do_superusuario ((true)) WHERE trocado_em IS NULL;
CREATE TABLE IF NOT EXISTS papeis (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario      text NOT NULL,
    papel        text NOT NULL,
    concedido_em timestamptz NOT NULL DEFAULT now(),
    revogado_em  timestamptz
);
-- toda conta nova passa por aqui: a de uma empresa ve tudo dela; a de um funcionario, nada ainda
CREATE OR REPLACE FUNCTION criar_conta(novo text, novo_hash text, dela bigint, e_empresa boolean) RETURNS void
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    -- quem tem memoria ou papel (o terminal, por exemplo) nao pode ser imitado
    IF EXISTS (SELECT 1 FROM lembrancas WHERE lower(usuario) = novo)
       OR EXISTS (SELECT 1 FROM papeis WHERE lower(usuario) = novo) THEN
        RAISE EXCEPTION 'nome com dono' USING ERRCODE = 'unique_violation';
    END IF;
    INSERT INTO usuarios (nome, senha_hash, empresa_id, ve_tudo) VALUES (novo, novo_hash, dela, e_empresa);
    IF e_empresa THEN
        INSERT INTO papeis (usuario, papel) VALUES (novo, 'empresa');
    END IF;
END $$;
CREATE OR REPLACE FUNCTION cadastrar_com_convite(codigo text, novo text, novo_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE convite convites;
BEGIN
    UPDATE convites SET usado_por = novo, usado_em = now()
    WHERE codigo_hash = codigo AND usado_em IS NULL AND expira_em > now()
    AND empresa_id IN (SELECT id FROM empresas WHERE desativada_em IS NULL) RETURNING * INTO convite;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Convite inválido, já usado ou vencido. Peça outro.';
    END IF;
    PERFORM criar_conta(novo, novo_hash, convite.empresa_id, convite.para_empresa);
END $$;
-- o cadastro aberto da tela: sempre uma empresa NOVA, nunca uma que ja existe. O limite conta todas as empresas
-- da ultima hora, para o link publico nao virar uma fabrica de contas
CREATE OR REPLACE FUNCTION cadastrar_empresa(o_nome text, novo text, novo_hash text, maximo_por_hora integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE dela bigint;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('cadastrar_empresa')); -- um por vez: juntos, passariam do limite
    IF (SELECT count(*) FROM empresas WHERE criada_em > now() - interval '1 hour') >= maximo_por_hora THEN
        RAISE EXCEPTION 'Muitas empresas novas agora há pouco. Tente de novo daqui a uma hora.';
    END IF;
    IF EXISTS (SELECT 1 FROM empresas WHERE lower(nome) = lower(o_nome)) THEN
        RAISE EXCEPTION 'Já existe uma empresa com esse nome. Se é a sua, peça a conta a quem cuida dela; se não, complete o nome.';
    END IF;
    INSERT INTO empresas (nome) VALUES (o_nome) RETURNING id INTO dela;
    PERFORM criar_conta(novo, novo_hash, dela, true);
END $$;
REVOKE ALL ON FUNCTION criar_conta(text, text, bigint, boolean), cadastrar_com_convite(text, text, text),
    cadastrar_empresa(text, text, text, integer) FROM PUBLIC;
-- apaga UMA conta inteira. O app nao tem DELETE nas tabelas nem chama esta funcao: so as que conferem
-- antes quem pede (admin_apagar e apagar_subconta)
CREATE OR REPLACE FUNCTION apagar_conta(alvo text) RETURNS void
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    DELETE FROM usuarios WHERE nome = alvo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'conta nao encontrada';
    END IF;
    DELETE FROM lembrancas WHERE lower(usuario) = alvo;
    DELETE FROM papeis WHERE lower(usuario) = alvo;
    DELETE FROM filtros_da_pessoa WHERE usuario = alvo;
    UPDATE convites SET usado_por = NULL WHERE usado_por = alvo;
END $$;
REVOKE ALL ON FUNCTION apagar_conta(text) FROM PUBLIC;
-- O QUE A CONTA EMPRESA FAZ (o "gestor", no codigo). O app nao pode escrever nessas tabelas: so chama as funcoes abaixo, e cada
-- uma confere aqui dentro que "quem" manda na empresa e que o "alvo" e dela.
CREATE OR REPLACE FUNCTION empresa_do_gestor(quem text) RETURNS bigint
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
DECLARE da_pessoa bigint;
BEGIN
    SELECT u.empresa_id INTO da_pessoa FROM usuarios u JOIN empresas e ON e.id = u.empresa_id
    WHERE u.nome = quem AND u.desativado_em IS NULL AND e.desativada_em IS NULL AND EXISTS (
        SELECT 1 FROM papeis p WHERE lower(p.usuario) = quem AND p.revogado_em IS NULL
        AND p.papel = 'empresa');
    IF da_pessoa IS NULL THEN
        RAISE EXCEPTION 'Só a conta Empresa faz isso.';
    END IF;
    RETURN da_pessoa;
END $$;
CREATE OR REPLACE FUNCTION conferir_subconta(quem text, alvo text) RETURNS void
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
BEGIN
    -- a mesma frase para conta de outra empresa e para conta que nao existe: nao conta qual das duas
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE nome = alvo AND empresa_id = empresa_do_gestor(quem)) THEN
        RAISE EXCEPTION 'Não existe essa conta na sua empresa.';
    END IF;
END $$;
-- para senha e exclusao: so funcionario. Quem tem papel perde o papel antes, em outro passo
CREATE OR REPLACE FUNCTION conferir_funcionario(quem text, alvo text) RETURNS void
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_subconta(quem, alvo);
    IF alvo = quem THEN
        RAISE EXCEPTION 'Isto não vale para a sua própria conta.';
    END IF;
    IF EXISTS (SELECT 1 FROM papeis WHERE lower(usuario) = alvo AND revogado_em IS NULL) THEN
        RAISE EXCEPTION 'Esta conta também é Empresa. Tire esse papel dela antes.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION gerar_senha(quem text, alvo text, novo_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_funcionario(quem, alvo);
    UPDATE usuarios SET senha_hash = novo_hash, senha_provisoria = true, senha_gerada_por = quem, senha_gerada_em = now()
    WHERE nome = alvo AND desativado_em IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Reative a conta antes de gerar uma senha.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION apagar_subconta(quem text, alvo text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_funcionario(quem, alvo);
    PERFORM apagar_conta(alvo);
END $$;
CREATE OR REPLACE FUNCTION criar_subconta(quem text, novo text, novo_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM criar_conta(novo, novo_hash, empresa_do_gestor(quem), false);
    PERFORM gerar_senha(quem, novo, novo_hash);
END $$;
CREATE OR REPLACE FUNCTION criar_convite(quem text, codigo text, dias integer) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
    INSERT INTO convites (codigo_hash, expira_em, empresa_id)
    VALUES (codigo, now() + make_interval(days => least(dias, 30)), empresa_do_gestor(quem));
$$;
CREATE OR REPLACE FUNCTION mudar_gestor(quem text, alvo text, ligar boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_subconta(quem, alvo);
    IF alvo = quem THEN
        RAISE EXCEPTION 'Ninguém muda o próprio papel.';
    END IF;
    UPDATE papeis SET revogado_em = now()
    WHERE lower(usuario) = alvo AND papel = 'empresa' AND revogado_em IS NULL;
    IF ligar THEN
        INSERT INTO papeis (usuario, papel) VALUES (alvo, 'empresa');
    END IF;
END $$;
CREATE OR REPLACE FUNCTION ativar_conta(quem text, alvo text, ligar boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_subconta(quem, alvo);
    IF alvo = quem THEN
        RAISE EXCEPTION 'Você não pode desativar a sua própria conta.';
    END IF;
    UPDATE usuarios SET desativado_em = CASE WHEN ligar THEN NULL ELSE coalesce(desativado_em, now()) END
    WHERE nome = alvo;
END $$;
-- troca, de uma vez, tudo o que a pessoa ve: {"vendedor": {"valores": ["12"], "regras": {"*": "vendedor_id"}}}
CREATE OR REPLACE FUNCTION mudar_acesso(quem text, alvo text, tudo boolean, filtros jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_subconta(quem, alvo);
    UPDATE usuarios SET ve_tudo = tudo WHERE nome = alvo;
    UPDATE filtros_da_pessoa SET removido_em = now() WHERE usuario = alvo AND removido_em IS NULL;
    INSERT INTO filtros_da_pessoa (usuario, nome, valores, regras)
    SELECT alvo, f.key, ARRAY(SELECT jsonb_array_elements_text(f.value -> 'valores')), f.value -> 'regras' FROM jsonb_each(filtros) f
    WHERE NOT tudo;
END $$;
CREATE OR REPLACE FUNCTION desconectar_banco(quem text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE conexoes SET desconectada_em = now(), senha_cifrada = NULL
    WHERE empresa_id = empresa_do_gestor(quem) AND desconectada_em IS NULL;
$$;
-- cada funcionario da empresa volta a nao ver nada
CREATE OR REPLACE FUNCTION recomecar_acessos(dela bigint) RETURNS void
LANGUAGE sql SET search_path = public, pg_temp AS $$
    UPDATE filtros_da_pessoa SET removido_em = now() WHERE removido_em IS NULL
    AND usuario IN (SELECT nome FROM usuarios WHERE empresa_id = dela);
    UPDATE usuarios u SET ve_tudo = false WHERE u.empresa_id = dela AND NOT EXISTS (
        SELECT 1 FROM papeis p WHERE lower(p.usuario) = u.nome AND p.revogado_em IS NULL);
$$;
-- devolve true quando o banco e outro: os filtros antigos falavam das tabelas do anterior, e aplicados
-- nas novas mostrariam o pedaco errado. Entao cada funcionario volta a nao ver nada
CREATE OR REPLACE FUNCTION conectar_banco(quem text, o_tipo text, o_host text, a_porta integer, o_banco text,
    o_usuario text, a_senha text, o_certificado text, os_schemas text[]) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE dela bigint := empresa_do_gestor(quem);
        ultima conexoes;
        trocou boolean;
BEGIN
    PERFORM 1 FROM empresas WHERE id = dela FOR UPDATE; -- duas trocas ao mesmo tempo entram em fila
    SELECT * INTO ultima FROM conexoes WHERE empresa_id = dela ORDER BY id DESC LIMIT 1;
    trocou := (ultima.tipo, ultima.host, ultima.porta, ultima.banco) IS DISTINCT FROM (o_tipo, o_host, a_porta, o_banco);
    PERFORM desconectar_banco(quem);
    INSERT INTO conexoes (empresa_id, tipo, host, porta, banco, usuario, senha_cifrada, certificado, schemas)
    VALUES (dela, o_tipo, o_host, a_porta, o_banco, o_usuario, a_senha, o_certificado, os_schemas);
    IF trocou THEN
        PERFORM recomecar_acessos(dela);
    END IF;
    RETURN trocou;
END $$;
CREATE OR REPLACE FUNCTION escolher_ia(quem text, o_provedor text, o_modelo text, o_token text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
    INSERT INTO inteligencias (empresa_id, provedor, modelo, token_cifrado)
    VALUES (empresa_do_gestor(quem), o_provedor, o_modelo, o_token)
    ON CONFLICT (empresa_id) DO UPDATE SET provedor = excluded.provedor, modelo = excluded.modelo,
        token_cifrado = excluded.token_cifrado, conectada_em = now();
$$;
CREATE OR REPLACE FUNCTION desligar_ia(quem text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
    DELETE FROM inteligencias WHERE empresa_id = empresa_do_gestor(quem);
$$;
REVOKE ALL ON FUNCTION escolher_ia(text, text, text, text), desligar_ia(text), desconectar_banco(text),
    conectar_banco(text, text, text, integer, text, text, text, text, text[]),
    empresa_do_gestor(text), conferir_subconta(text, text),
    conferir_funcionario(text, text), gerar_senha(text, text, text), apagar_subconta(text, text),
    criar_subconta(text, text, text),
    criar_convite(text, text, integer), mudar_gestor(text, text, boolean),
    ativar_conta(text, text, boolean), mudar_acesso(text, text, boolean, jsonb) FROM PUBLIC;
-- O QUE O ADMINISTRADOR FAZ na pagina /admin. Cada funcao confere aqui dentro que "quem" e administrador
CREATE OR REPLACE FUNCTION conferir_administrador(quem text) RETURNS void
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM administradores WHERE email = quem AND desativado_em IS NULL) THEN
        RAISE EXCEPTION 'Só o administrador do Oráculo faz isso.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION mudar_papel_empresa(alvo text, ligar boolean) RETURNS boolean
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE tem boolean := EXISTS (SELECT 1 FROM papeis WHERE lower(usuario) = alvo AND papel = 'empresa' AND revogado_em IS NULL);
BEGIN
    IF ligar AND NOT tem THEN
        INSERT INTO papeis (usuario, papel) VALUES (alvo, 'empresa');
    ELSIF tem AND NOT ligar THEN
        UPDATE papeis SET revogado_em = now() WHERE lower(usuario) = alvo AND papel = 'empresa' AND revogado_em IS NULL;
    END IF;
    RETURN tem <> ligar;
END $$;
-- "provisoria": a pessoa entra com ela e cria a propria
DROP FUNCTION IF EXISTS admin_gerar_senha(text, text, text);
CREATE OR REPLACE FUNCTION admin_mudar_senha(quem text, alvo text, novo_hash text, provisoria boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_administrador(quem);
    -- quem mudou aparece para a pessoa: o cargo, e nao o e-mail com que o administrador entra
    UPDATE usuarios SET senha_hash = novo_hash, senha_provisoria = provisoria, senha_gerada_em = now(),
        senha_gerada_por = 'O administrador do Oráculo' WHERE nome = alvo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Não existe essa conta.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION admin_mudar_senha_de_administrador(quem text, alvo text, novo_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_administrador(quem);
    IF alvo = quem THEN -- a propria pede a senha atual: uma sessao esquecida aberta nao toma a conta
        RAISE EXCEPTION 'A sua própria senha muda em Alterar senha, no alto da página.';
    END IF;
    UPDATE administradores SET senha_hash = novo_hash WHERE email = alvo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Não existe esse administrador.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION admin_criar_conta(quem text, novo text, novo_hash text, dela bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_administrador(quem);
    PERFORM conferir_empresa_ativa(dela);
    PERFORM criar_conta(novo, novo_hash, dela, true);
    PERFORM admin_mudar_senha(quem, novo, novo_hash, true);
END $$;
CREATE OR REPLACE FUNCTION conferir_empresa_ativa(numero bigint) RETURNS void
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM empresas WHERE id = numero AND desativada_em IS NULL) THEN
        RAISE EXCEPTION 'Escolha uma empresa ativa.';
    END IF;
END $$;
-- o formulario da conta, de uma vez: grava tudo ou nada
CREATE OR REPLACE FUNCTION admin_salvar_conta(quem text, alvo text, o_apelido text, o_email text, e_empresa boolean, ativa boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_administrador(quem);
    UPDATE usuarios SET apelido = o_apelido, desativado_em = CASE WHEN ativa THEN NULL ELSE coalesce(desativado_em, now()) END
    WHERE nome = alvo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Não existe essa conta.';
    END IF;
    PERFORM mudar_papel_empresa(alvo, e_empresa);
    IF o_email <> alvo THEN
        IF NOT ativa THEN
            RAISE EXCEPTION 'Para trocar o e-mail, deixe a conta ativa.';
        END IF;
        IF EXISTS (SELECT 1 FROM lembrancas WHERE lower(usuario) = o_email)
           OR EXISTS (SELECT 1 FROM papeis WHERE lower(usuario) = o_email) THEN
            RAISE EXCEPTION 'nome com dono' USING ERRCODE = 'unique_violation';
        END IF;
        PERFORM trocar_email(alvo, o_email);
    END IF;
END $$;
CREATE OR REPLACE FUNCTION admin_agir_nas_contas(quem text, alvos text[], acao text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE mudaram bigint;
BEGIN
    PERFORM conferir_administrador(quem);
    IF acao IN ('ativar', 'desativar') THEN
        UPDATE usuarios SET desativado_em = CASE WHEN acao = 'desativar' THEN now() END
        WHERE nome = ANY (alvos) AND (desativado_em IS NULL) = (acao = 'desativar');
        GET DIAGNOSTICS mudaram = ROW_COUNT;
    ELSIF acao IN ('dar_empresa', 'tirar_empresa') THEN
        SELECT count(*) FILTER (WHERE mudar_papel_empresa(nome, acao = 'dar_empresa')) INTO mudaram
        FROM usuarios WHERE nome = ANY (alvos);
    ELSE
        RAISE EXCEPTION 'Essa ação não existe.';
    END IF;
    RETURN mudaram;
END $$;
-- apaga de verdade, tudo ou nada, e devolve quantos. Uma empresa leva as contas dela; uma conta, tudo o que e dela
DROP FUNCTION IF EXISTS admin_apagar_conta(text, text);
CREATE OR REPLACE FUNCTION admin_apagar(quem text, secao text, chaves text[]) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE apagados bigint;
        numeros bigint[];
        antiga text;
BEGIN
    PERFORM conferir_administrador(quem);
    IF secao = 'contas' THEN
        SELECT count(*) INTO apagados FROM usuarios WHERE nome = ANY (chaves);
        PERFORM apagar_conta(nome) FROM usuarios WHERE nome = ANY (chaves);
        RETURN apagados;
    ELSIF secao = 'administradores' THEN
        IF quem = ANY (chaves) THEN -- assim sempre sobra um
            RAISE EXCEPTION 'Você não pode apagar a sua própria conta de administrador.';
        END IF;
        DELETE FROM administradores WHERE email = ANY (chaves);
        GET DIAGNOSTICS apagados = ROW_COUNT;
        RETURN apagados;
    END IF;
    numeros := chaves::bigint[];
    IF secao = 'empresas' THEN
        PERFORM apagar_conta(nome) FROM usuarios WHERE empresa_id = ANY (numeros);
        DELETE FROM convites WHERE empresa_id = ANY (numeros);
        DELETE FROM conexoes WHERE empresa_id = ANY (numeros);
        DELETE FROM inteligencias WHERE empresa_id = ANY (numeros);
        -- tabelas de versoes antigas, que ainda podem existir e prenderiam a empresa
        FOREACH antiga IN ARRAY ARRAY['auditoria', 'atos_do_gestor', 'regras_de_filtro'] LOOP
            IF to_regclass(antiga) IS NOT NULL THEN
                EXECUTE format('DELETE FROM %I WHERE empresa_id = ANY ($1)', antiga) USING numeros;
            END IF;
        END LOOP;
        DELETE FROM empresas WHERE id = ANY (numeros);
    ELSIF secao = 'convites' THEN
        DELETE FROM convites WHERE id = ANY (numeros);
    ELSIF secao = 'memorias' THEN
        DELETE FROM lembrancas WHERE id = ANY (numeros);
    ELSIF secao = 'filtros' THEN
        DELETE FROM filtros_da_pessoa WHERE id = ANY (numeros);
    ELSIF secao = 'inteligencias' THEN
        DELETE FROM inteligencias WHERE empresa_id = ANY (numeros);
    ELSIF secao = 'bancos' THEN
        -- conectar_banco compara com a ultima conexao para saber se o banco e outro. Sem ela, filtros feitos para
        -- um banco valeriam em outro: por isso os funcionarios dessas empresas voltam a nao ver nada
        PERFORM recomecar_acessos(empresa_id) FROM conexoes WHERE id = ANY (numeros);
        DELETE FROM conexoes WHERE id = ANY (numeros);
    ELSE
        RAISE EXCEPTION 'Aqui não se apaga nada.';
    END IF;
    GET DIAGNOSTICS apagados = ROW_COUNT;
    RETURN apagados;
END $$;
-- sem numero, cria. Devolve o numero da empresa
CREATE OR REPLACE FUNCTION admin_salvar_empresa(quem text, numero bigint, o_nome text, ativa boolean) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE dela bigint := numero;
BEGIN
    PERFORM conferir_administrador(quem);
    IF EXISTS (SELECT 1 FROM empresas WHERE lower(nome) = lower(o_nome) AND id IS DISTINCT FROM numero) THEN
        RAISE EXCEPTION 'Já existe uma empresa com esse nome.';
    END IF;
    IF numero IS NULL THEN
        INSERT INTO empresas (nome) VALUES (o_nome) RETURNING id INTO dela;
    END IF;
    UPDATE empresas SET nome = o_nome, desativada_em = CASE WHEN ativa THEN NULL ELSE coalesce(desativada_em, now()) END
    WHERE id = dela;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Não existe essa empresa.';
    END IF;
    RETURN dela;
END $$;
CREATE OR REPLACE FUNCTION admin_ativar_empresas(quem text, numeros bigint[], ligar boolean) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE mudaram bigint;
BEGIN
    PERFORM conferir_administrador(quem);
    UPDATE empresas SET desativada_em = CASE WHEN NOT ligar THEN now() END
    WHERE id = ANY (numeros) AND (desativada_em IS NULL) <> ligar;
    GET DIAGNOSTICS mudaram = ROW_COUNT;
    RETURN mudaram;
END $$;
CREATE OR REPLACE FUNCTION admin_criar_convite(quem text, codigo text, dias integer, dela bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM conferir_administrador(quem);
    PERFORM conferir_empresa_ativa(dela);
    INSERT INTO convites (codigo_hash, expira_em, empresa_id, para_empresa)
    VALUES (codigo, now() + make_interval(days => least(dias, 30)), dela, true);
END $$;
REVOKE ALL ON FUNCTION recusar_login_repetido(), conferir_administrador(text), mudar_papel_empresa(text, boolean),
    conferir_empresa_ativa(bigint), admin_mudar_senha(text, text, text, boolean), admin_criar_conta(text, text, text, bigint),
    admin_mudar_senha_de_administrador(text, text, text), recomecar_acessos(bigint),
    admin_salvar_conta(text, text, text, text, boolean, boolean), admin_agir_nas_contas(text, text[], text),
    admin_apagar(text, text, text[]), admin_salvar_empresa(text, bigint, text, boolean),
    admin_ativar_empresas(text, bigint[], boolean), admin_criar_convite(text, text, integer, bigint) FROM PUBLIC;
"""
# regra do projeto: toda tabela nasce com indice para cada ligacao (REFERENCES) e para cada coluna usada
# em busca. Chave primaria e UNIQUE ja criam o seu. test_seguranca confere
INDICES = """
CREATE INDEX IF NOT EXISTS lembrancas_da_conta ON lembrancas (usuario, id); -- com as esquecidas
CREATE INDEX IF NOT EXISTS lembrancas_por_nome ON lembrancas (lower(usuario));
CREATE INDEX IF NOT EXISTS papeis_da_conta ON papeis (lower(usuario), id);
CREATE INDEX IF NOT EXISTS usuarios_da_empresa ON usuarios (empresa_id, nome);
CREATE INDEX IF NOT EXISTS usuarios_por_quem_gerou_a_senha ON usuarios (senha_gerada_por)
    WHERE senha_gerada_por IS NOT NULL;
CREATE INDEX IF NOT EXISTS empresas_por_nome ON empresas (lower(nome));
CREATE INDEX IF NOT EXISTS empresas_por_data ON empresas (criada_em); -- o limite do cadastro aberto
CREATE UNIQUE INDEX IF NOT EXISTS convites_por_numero ON convites (id);
CREATE INDEX IF NOT EXISTS convites_da_empresa ON convites (empresa_id, expira_em);
CREATE INDEX IF NOT EXISTS convites_por_validade ON convites (expira_em);
CREATE INDEX IF NOT EXISTS convites_de_quem_usou ON convites (usado_por) WHERE usado_por IS NOT NULL;
CREATE INDEX IF NOT EXISTS filtros_da_conta ON filtros_da_pessoa (usuario);
CREATE INDEX IF NOT EXISTS conexoes_da_empresa ON conexoes (empresa_id, id);
-- a ordem com que essas listas da administracao abrem: do mais novo para o mais antigo
CREATE INDEX IF NOT EXISTS lembrancas_por_data ON lembrancas (criada_em, id);
CREATE INDEX IF NOT EXISTS conexoes_por_data ON conexoes (conectada_em, id);
CREATE INDEX IF NOT EXISTS inteligencias_por_data ON inteligencias (conectada_em, empresa_id);
-- a busca da administracao procura um pedaco do texto em qualquer posicao
CREATE INDEX IF NOT EXISTS usuarios_busca ON usuarios USING gin (nome gin_trgm_ops, apelido gin_trgm_ops);
CREATE INDEX IF NOT EXISTS empresas_busca ON empresas USING gin (nome gin_trgm_ops);
CREATE INDEX IF NOT EXISTS lembrancas_busca ON lembrancas USING gin (texto gin_trgm_ops, usuario gin_trgm_ops);
CREATE INDEX IF NOT EXISTS filtros_busca ON filtros_da_pessoa USING gin (usuario gin_trgm_ops, nome gin_trgm_ops);
CREATE INDEX IF NOT EXISTS convites_busca ON convites USING gin (usado_por gin_trgm_ops);
CREATE INDEX IF NOT EXISTS administradores_busca ON administradores USING gin (email gin_trgm_ops);
"""
# as contas que ja existiam entram na primeira empresa e continuam vendo tudo, como antes
PRIMEIRA_EMPRESA = """
INSERT INTO empresas (nome) SELECT 'Minha empresa' WHERE NOT EXISTS (SELECT 1 FROM empresas)"""
MIGRACAO = """
UPDATE usuarios SET empresa_id = 1, ve_tudo = true WHERE empresa_id IS NULL;
UPDATE convites SET empresa_id = 1 WHERE empresa_id IS NULL;
UPDATE papeis SET papel = 'empresa' WHERE papel = 'gestor'; -- o nome antigo (pedido do usuario, 23/12/2026)
-- a tabela do tempo em que duas empresas dividiam um banco fica, sem uso e sem acesso do app
DO $$ BEGIN
    IF to_regclass('regras_de_filtro') IS NOT NULL THEN
        REVOKE ALL ON regras_de_filtro FROM oraculo_app;
    END IF;
END $$;
"""
# sem DELETE, e so a data de esquecimento pode mudar: o historico fica garantido
# usuarios: o app troca a senha e o apelido; so cria conta e renomeia por funcoes, que conferem o
# convite ou criam uma empresa nova (e nunca remove nem reativa)
# convites: o app so le; usar e criar, so pelas funcoes. O de conta Empresa, so o administrador cria
# administradores: o app confere o login e troca a senha; nunca cria nem reativa um
# papeis: o app so le, para ninguem se promover pelo chat; o que o gestor pode fazer passa pelas
# funcoes, que conferem a empresa dele
PERMISSOES = (
    "GRANT SELECT, INSERT, UPDATE (esquecida_em) ON lembrancas TO {0}; "
    "REVOKE INSERT ON usuarios FROM {0}; REVOKE ALL ON convites FROM {0}; "
    "GRANT SELECT, UPDATE (senha_hash, apelido, senha_provisoria) ON usuarios TO {0}; "
    "GRANT SELECT ON convites TO {0}; "
    "GRANT SELECT ON papeis TO {0}; "
    "GRANT EXECUTE ON FUNCTION trocar_email(text, text) TO {0}; "
    "REVOKE ALL ON FUNCTION apagar_conta(text) FROM {0}; "
    "GRANT SELECT, UPDATE (senha_hash) ON administradores TO {0}; "
    "GRANT EXECUTE ON FUNCTION admin_criar_conta(text, text, text, bigint), "
    "admin_salvar_conta(text, text, text, text, boolean, boolean), admin_mudar_senha(text, text, text, boolean), "
    "admin_mudar_senha_de_administrador(text, text, text), admin_apagar(text, text, text[]), admin_agir_nas_contas(text, text[], text), "
    "admin_salvar_empresa(text, bigint, text, boolean), admin_ativar_empresas(text, bigint[], boolean), "
    "admin_criar_convite(text, text, integer, bigint) TO {0}; "
    "GRANT SELECT ON empresas, conexoes, inteligencias, filtros_da_pessoa TO {0}; "
    "GRANT EXECUTE ON FUNCTION criar_convite(text, text, integer), mudar_gestor(text, text, boolean), "
    "gerar_senha(text, text, text), apagar_subconta(text, text), criar_subconta(text, text, text), "
    "cadastrar_com_convite(text, text, text), cadastrar_empresa(text, text, text, integer), "
    "ativar_conta(text, text, boolean), mudar_acesso(text, text, boolean, jsonb), "
    "escolher_ia(text, text, text, text), desligar_ia(text), desconectar_banco(text), conectar_banco(text, text, text, integer, text, text, text, text, text[]) TO {0}"
)


def main(nome=armazem.NOME_BANCO):
    preparo.main()
    preparo.criar_banco_se_faltar(nome)
    preparo.criar_usuario(armazem.USUARIO, armazem.SENHA)
    with preparo.conectar_admin(nome) as conexao:
        conexao.execute(ESTRUTURA)
        conexao.execute(INDICES)
        conexao.execute(PRIMEIRA_EMPRESA)
        conexao.execute(MIGRACAO)
        conexao.execute(sql.SQL(PERMISSOES).format(sql.Identifier(armazem.USUARIO)))
    print(f'Memória pronta no banco "{nome}".')


if __name__ == "__main__":
    main()
