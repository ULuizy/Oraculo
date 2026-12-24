# Instruções para o Claude neste projeto

## Manter a documentação atualizada
Ao mudar estrutura, comandos, decisões, o que foi testado ou próximos passos, atualize este
arquivo na mesma tarefa. `README.md` (uso, modelos, limitações) e `FERRAMENTAS.md`
(programas, bibliotecas, versões) são para pessoas: mantenha-os coerentes e confira na fonte
antes de mudar dados de modelos ou preços.

## O projeto
Assistente em português que conversa sobre qualquer assunto (como um GPT) e **consulta o
banco sempre que a pergunta pedir dados da empresa**.

**Objetivo do produto (dito pelo usuário em 22/12/2026: "nunca esqueça disso"):** empresas conectam o
próprio banco de dados de forma fácil, escolhem IA local ou na nuvem (como o GPT) e consultam seus
dados conversando. Toda decisão deve aproximar disso. **Os 4 objetivos e
o andamento de cada um estão em `app/OBJETIVOS.md`: leia antes de mudar algo grande e atualize o status.** IA na nuvem (GPT, Claude,
Gemini, Grok e DeepSeek) feita em 23/12/2026, ainda não testada com um token de verdade. Falta a camada semântica por empresa.
Fase atual: protótipo no PC, no terminal e na web (FastAPI + Vue 3). Depois: servidor na nuvem.

## Como me ajudar
- Responda em português, em linguagem simples.
- Sou iniciante: **me ensine enquanto fazemos**.
- Avance em passos pequenos.
- Seja honesto sobre limitações, erros e o que não foi testado.

## Código sempre limpo e otimizado
- Nomes claros em português; funções curtas, com uma responsabilidade.
- Sem código repetido, morto ou "para o futuro".
- Erros com mensagem que diga o que fazer; o chat não pode cair por uma pergunta.
- Nunca esconder informação (ex.: resultado cortado, resposta sem consultar o banco).
- **Tabela do Oráculo sempre com índices (regra do usuário, 23/12/2026):** ao criar ou mudar uma, ponha em
  `INDICES` (`scripts/preparar_memoria.py`) um para cada ligação e cada coluna buscada, e a busca no teste
  `test_toda_tabela_tem_chave_e_indice...`. Vale só para os nossos bancos: no da empresa, só lemos.
- Biblioteca padrão primeiro; dependência nova exige motivo e entra no `requirements.txt`.

## Estrutura
```
app/config.py
app/nucleo/    chat.py (fluxo), decisao.py (o que consultar), modelo.py (LLM: a local e a troca pela da nuvem),
               provedores/ (um arquivo por IA da nuvem), inteligencias.py (qual IA cada empresa usa), banco.py (o Acesso de cada pessoa),
               conectores/ (um arquivo por tipo de banco; rede.py: endereço e SSL; por_conector.py), conexoes.py, cofre.py, internet.py, memoria.py, armazem.py,
               usuarios.py (login do chat), administradores.py (login do /admin), contas.py (/usuario), permissoes.py,
               secoes.py (o que o /admin lista e abre), administracao.py (o que ele muda), servicos.py,
               atendimento.py (porta única para o chat), empresas.py, gestao.py (o que o gestor faz),
               validador.py, filtros.py
app/terminal/  conversa.py (laço e comandos), janela.py, tela.py, monitor.py, area_de_transferencia.py
app/api/       aplicacao.py (monta o FastAPI), rotas/ (conta, conversa, ia, administracao, empresa, banco, inteligencia), sessoes.py, sessoes_do_administrador.py,
               esquemas.py (Pydantic), selo.py (senha cifrada), transmissao.py (resposta aos poucos), protecao.py (CSP, limites)
               nucleo não importa terminal nem api
conector/  o Conector, que a empresa instala ao lado do banco dela (conector.py: a porta; bancos.py: cada tipo; requirements.txt, Dockerfile, LEIA-ME.md); a tela entrega em .zip
oraculo/   ALMA.md (personalidade; ALMA_PADRAO.md é o modelo das empresas novas), BANCO.md (o que são as tabelas que o modelo confunde),
           MEMORIA.md (anotações à mão; pessoal, fora do repositório)
scripts/   instalar.py, preparar_banco.py (cluster e segredos do .env),
           preparar_memoria.py (banco "oraculo"), usuarios.py, empresas.py
testes/    test_fluxo.py, test_api.py, test_seguranca.py, test_empresas.py, test_administracao.py, test_conector.py, test_nuvem.py, test_mysql.py, test_rede.py,
           postgres_temporario.py (cluster com SSL só dos testes), conector_ligado.py (o Conector com HTTPS nos testes), avaliar_modelo.py
dados/     cluster pg/, cópias, certificados/   (sensível)
postgres/  PostgreSQL 15.20 portátil        .venv/  bibliotecas
instalar.bat, iniciar.bat, parar.bat, web.bat, usuarios.bat, empresas.bat, requirements.txt
E:\Frontend Oraculo\  tela web em Vue 3 + Vite, outro repositório: src/paginas, src/componentes (empresa/), src/admin (o /admin inteiro),
           src/estado (dados divididos), src/alma (íris e céu), src/estilos, testes/. O servidor entrega dist/
```

## Comandos (em `E:\llm`; sempre o Python da `.venv`)
- `iniciar.bat` / `parar.bat`
- `instalar.bat` (idempotente): `.venv`, bibliotecas, modelo, banco e o comando `oraculo`.
  Python, Ollama e PostgreSQL portátil são postos à mão. Testado neste PC e numa pasta
  vazia (até apontar o que falta); **não testado num PC novo de verdade**
- `oraculo` (de qualquer pasta): atalho em `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`,
  criado pelo instalador, que chama o `iniciar.bat`
- `web.bat`: servidor web (`-m app.api`), porta 8050
- Em `E:\Frontend Oraculo`: `npm run build` (**obrigatório depois de mudar a tela**), `npm run dev`, `npm test`
- `.venv\Scripts\python -m unittest`
- `.venv\Scripts\python -m testes.avaliar_modelo [modelo]`
- `.venv\Scripts\python -m scripts.preparar_memoria` (idempotente; nada é apagado)

## Como o chat funciona
0. **A LLM decide sozinha o que consultar** (pedido do usuário, 22/12/2026; `decisao.py`): recebe as
   ferramentas `consultar_banco` e `pesquisar_internet` e pede nenhuma, uma ou as duas. Depois de cada
   consulta decide de novo, vendo o resultado (até 3.000 caracteres); cada fonte é usada no máximo uma
   vez. Vale para qualquer modelo: quem não tem "tools" na ficha do Ollama recebe a escolha como JSON
   (`modelo.escolher_ferramentas`). A decisão **não** lê a lista de tabelas. As ferramentas não têm
   argumentos de propósito: SQL e texto da busca são escritos em etapas próprias.
1. No banco: o modelo vê os nomes das tabelas e o `oraculo/BANCO.md` e escolhe até 5, ou nenhuma.
   A lista vai agrupada por schema, e toda tabela se chama "schema.tabela".
2. Recebe colunas, chaves estrangeiras e índices delas, das referenciadas e das que ligam
   duas delas, e escreve até 5 consultas (uma por informação pedida).
3. O programa executa uma a uma (um comando por vez é trava de segurança); com erro, pede
   tudo de novo uma vez. Se só parte funcionar, responde com ela e avisa.
4. O modelo redige a resposta (streaming). Contexto: 8.192 tokens, 1.500 reservados para a
   resposta; linhas que não cabem ficam de fora, com aviso.

O histórico guarda a conversa inteira enquanto o chat está aberto (pedido do usuário; na web,
enquanto a sessão durar), com o SQL usado e também as falhas, para "por que não?" e "e só os
deste mês?" fazerem sentido. O modelo só lê o que cabe: o mais antigo fica de fora, com aviso
(`modelo.historico_cortado`). Conversa longa deixa cada chamada mais lenta.

Visual próprio (nome ORÁCULO, violeta e turquesa). `janela.py` (prompt_toolkit): tela
separada, conversa rolável (roda, PageUp/PageDown) e caixa fixa no rodapé. Arrastar o mouse
marca texto (na conversa ou na caixa; Shift+setas na caixa), `Ctrl+C` copia e `Ctrl+V` cola
(`area_de_transferencia.py`); sem nada marcado, `Ctrl+C` só interrompe, **nunca fecha o chat**;
o que é impresso com `print` cai na conversa; `monitor.py` acompanha o modelo. `servicos.py`
liga o banco e o Ollama. O usuário usa o **console clássico com Consolas**: só use símbolos
que ela tem (não tem `◆ ◇ ◐ ✕ ❯ ⎿` nem emojis). `tela.py` tem o cartão e as etapas, que
seguem o formato do Claude Code, **em tons apagados** (a conversa, em branco, é o principal):
(`● funcao(...)` verde ou vermelho, `└ o que fez · tokens ·
tempo`, SQL numerado e resultado, cortados em 12 linhas). A chamada mostrada deve ser o nome
real da função. Por padrão o **modo quieto** (`config.MOSTRAR_PASSOS = False`) esconde as
etapas: ficam o SQL, a resposta e, sempre, o aviso de resposta sem banco e o que mudou na
memória (`tela.detalhe(..., sempre=True)`). Perguntas sobre a estrutura do banco usam `banco.CATALOGO`.
O modelo carrega em segundo plano ao abrir; a barra mostra iniciando, pronto ou fora da memória.
Todo texto terminado precisa fechar a linha: a animação seguinte redesenha a linha atual e a
apagaria (já sumiu com a resposta no modo quieto; há teste em `test_fluxo.py` para isso).

## Chat pela web
- Reescrito em FastAPI + Vue 3 em 22/12/2026 (pedido do usuário). Uma tentativa anterior está nas
  branches `migracao-vue-fastapi` dos dois repositórios: não foi usada; não apagar sem perguntar.
- `app/api` escuta só em `127.0.0.1:8050`, entrega `dist/` e responde em linhas JSON (etapa, sql,
  aviso, texto, fim, memoria, erro). Reaproveita `chat.responder`, que roda numa thread; se a pessoa
  para ou fecha a aba, o modelo também para. `/docs` do FastAPI fica desligado de propósito.
- **Rotas (pedido do usuário, 23/12/2026: "parecida com o Django, uma função que faça sentido"):** ler é GET, mudar é POST, e o
  endereço diz o que é. No admin, cada seção tem as suas (`GET /contas?q=&o=&p=`, `GET /contas/ID`, `POST /contas/criar`, `/contas/acao`,
  `/contas/ID/salvar`), com os mesmos parâmetros do endereço da página. Nunca voltar a uma rota genérica (`/lista`, `/registro`) nem mandar
  na resposta o que a tela não mostra.
- Permissão nas rotas: `SessaoAtual`, `SessaoDoGestor` e, no `/api/admin`, `AdministradorAtual`. Rota nova usa uma delas.
  Só `/api/eu` e `/api/admin/eu` respondem 200 com `null` sem login: um 401 ali aparecia como erro no console.
- Login por **e-mail** e senha (pedido do usuário, 21/12/2026); o banco guarda só o hash (scrypt
  com sal; SHA-256 nas contas antigas). Contas antigas com nome simples (`camila`) continuam
  entrando até ganharem e-mail (`usuarios.bat unir camila EMAIL`). Conta nova: **cadastro aberto
  para empresa nova, sem convite** (pedido do usuário, 23/12/2026; `/cadastrar/empresa`, função `cadastrar_empresa`: sempre uma empresa nova,
  nunca uma que já existe; até `usuarios.EMPRESAS_POR_HORA` por hora, somando todos; e-mail não confirmado). Para entrar numa que já existe: convite
  (`usuarios.bat convite EMPRESA`, 1 conta, 7 dias) ou `usuarios.bat criar EMAIL EMPRESA`, sempre de **Empresa**; as de
  funcionário, só de dentro da conta da empresa. **Funcionário
  nunca se cadastra sem convite**, e o cadastro aberto nunca entra em empresa que já existe: o link é público. Dados de conta: ver "Segurança" (comando `/usuario`
  e Trocar senha, no menu da conta). `oraculo_app` não remove usuário nem cria convite. 5 senhas erradas
  bloqueiam o nome por 5 min (qualquer um pode provocar isso). Sessões ficam na memória do
  servidor (12 h). Memória por usuário (`armazem.como`).
- Na tela, nunca usar `v-html`; a CSP só permite arquivos próprios: não usar CDN, fonte externa
  nem `style=""` no HTML (o `:style` do Vue funciona).
- Visual (redesenho pedido pelo usuário em 21/12/2026; a pixel art foi aposentada): céu escuro
  violeta com névoa e estrelas, vidro escuro, fonte do sistema (Segoe UI; nenhuma fonte
  baixada). A **alma** (`src/alma/`) é uma íris em SVG que respira, olha para o mouse e muda com o
  estado (repouso, ouvindo, pensando, respondendo, lembrando, atenção); fundo em canvas.
  Em 22/12/2026 o usuário pediu "algo incrível" e, depois, que **não pesasse de forma alguma**: o
  céu parado durou pouco (o usuário sentiu falta) e virou duas telas WebGL: a névoa (`nevoa.js`) muda de
  forma, desenhada a 1/5 do tamanho e 10 vezes por segundo; as estrelas (`estrelas.js`) sobem, cintilam,
  mergulham na íris quando ela pensa e formam constelações, no mouse e em dois pontos que passeiam
  sozinhos. O JavaScript só calcula posições; uma camada só, 30 quadros por segundo. Se o Windows tirar
  a placa do navegador, o céu se refaz (`webglcontextrestored`). Ondas e pontos de luz (`efeitos.js`)
  existem por um ou dois segundos.
  A íris viaja entre as telas (View Transitions, `transicao.js`; só ela é fotografada,
  senão a página não aceita cliques durante a viagem), borda que acende no mouse (`luz.js`) e texto
  que acende ao chegar. Intensidade: `AJUSTES` em `src/alma/ajustes.js`. Com movimento reduzido no
  sistema (o Windows do usuário está assim) ela fica só um pouco mais lenta
  (`AJUSTES.calmaReduzida`), **nunca congelada**: congelada parecia travada. O usuário pediu
  movimento mais rápido e mais vida: o olho passeia sozinho quando o mouse para, olha para a
  caixa enquanto a pessoa digita, pisca, e os anéis acompanham o olhar. Com a aba
  escondida, a animação para.
- **Desempenho é exigência do usuário (22/12/2026): front e back leves.** Placa de vídeo com a conversa
  aberta: de 12,6% para cerca de 2%, com o céu vivo (medida num Chrome de teste). Não voltar atrás: nada de céu em canvas 2D do
  tamanho da tela nem de névoa em resolução cheia, de `backdrop-filter`, de animação CSS sem fim (só o cursor e o "pensando", enquanto responde) nem de
  variável CSS no `html` a cada quadro; no motor da alma, medir tudo antes de mexer. Mudou o visual?
  Meça de novo.
- **Nunca `localhost` no código, use `config.ESTE_PC`:** o Windows tenta antes o IPv6, onde o Ollama não
  escuta, e cada chamada ao modelo perdia 2 s. As medidas de tempo antigas deste arquivo incluem isso.
- O banco `oraculo` reaproveita até 4 conexões (`armazem.conexao`); abrir uma nova custava 27 ms por
  consulta. Antes de remover o banco num teste: `armazem.fechar_conexoes()`.
- **A tela só chama o servidor quando a pessoa clica (regra do usuário, 23/12/2026; vale também para o admin):** nada de
  ler antes, por tempo ou "para atualizar". A única exceção é `/eu` (ou `/admin/eu`) ao abrir a página, para saber quem é.
  O painel é lido ao abrir; se o Oráculo aprende algo, aparece "Atualizar". No admin, o menu vem junto com o login, as
  contagens só na página de início (`/totais`) e as empresas do filtro só em "Escolher empresa…" (`/empresas/opcoes`). A estrutura do banco da empresa
  só é lida se há filtro para mostrar ou em "Novo filtro". Medido no Chrome: 1 ou 2 chamadas por clique, 0 parado.
  Cada pedido pelo túnel custa cerca de 0,45 s: na primeira vez, o painel mostra "Carregando…".
- Conexão pelo túnel: o servidor manda um evento `vivo` a cada 10 s de silêncio (a tela ignora) e só
  fecha conexão parada depois de 120 s. **O efeito no túnel de verdade não foi medido.**
- Só sinais reais: selo "Consultou o banco" (evento `sql`), âmbar "Respondendo sem consultar o
  banco" (o `aviso`), "Pesquisou na internet"; clarão dourado quando chega `memoria`.
  **Não há sinal de "veio da memória"** nem data de alteração da alma: não foram inventados.
- Painel "Núcleo" (alma e memória; o usuário não gostou do primeiro, de grimório, e pediu
  "futurista e orgânico"): seções do `ALMA.md`/`MEMORIA.md` viram fragmentos numa veia de luz
  (`secoes()` em `src/texto.js`), memórias viram cápsulas que dissolvem ao esquecer, fundo de
  membrana. Quando chega o evento `memoria`, o painel oferece "Atualizar" (não recarrega sozinho).
- Navegação (pedido do usuário, 21/12/2026): trilho fino à esquerda (`TrilhoLateral.vue`) com Alma e
  Memória (o painel abre colado nele; clicar de novo fecha) e, embaixo, a inicial da conta, que
  abre Trocar senha e Sair. O topo só tem a marca. No celular o trilho vira gaveta (botão ☰).
- **Administração** (`/admin`, refeita em 23/12/2026; pedido do usuário: "tudo parecendo o admin do Django, estrutura
  robusta", e login de administrador que não entra no chat):
  - Quem administra fica na tabela `administradores`, fora de `usuarios`. Um gatilho no banco impede o mesmo e-mail nos dois
    lados. Cookie próprio (`oraculo_admin`, só em `/api/admin`; 2 h sem uso, 12 h no total) e contagem de senhas erradas à parte.
    O login do chat responde o mesmo de um e-mail que não existe. **Não juntar os dois logins de novo.**
  - `secoes.SECOES` descreve cada seção, como um ModelAdmin (colunas, detalhes da ficha, filtros, ordem, busca, ações); a tela se desenha
    com isso (`Lista.vue`, `FiltrosDaLista.vue`). Coluna nova: lá. Seção nova: lá e as rotas dela. Do pedido só entram valores; o que não
    existe, filtro também, dá 404.
  - Consultas (medido em 23/12/2026 com 50 mil contas e 200 mil memórias inventadas): cada clique faz de 2 a 4; a resposta de uma lista caiu de cerca de
    80 KB para 10 KB, e Memórias de 44 para 6,5 ms. Teste que segura isso: `test_cada_clique_traz_so_o_que...`. O total só é contado quando a página
    não basta para saber; `NULLS LAST` só em coluna `vazia` (com ele o `DESC` não usa o índice); ligação só `LEFT JOIN` pela chave.
    Ordenar contas por "Memórias" ainda conta todas (cerca de 115 ms nesse volume).
  - Mudanças: funções `admin_*` (`SECURITY DEFINER`), que recebem quem pede e conferem no banco (`conferir_administrador`).
    Conta criada aqui é sempre Empresa. Convites, filtros, bancos e administradores: nunca mostrar código, hash, endereço ou senha.
  - **O administrador apaga qualquer registro e muda a senha de qualquer um (pedido do usuário, 23/12/2026):** `POST /SECAO/apagar` (um ou
    vários; a pessoa escreve "apagar") chama `admin_apagar`, que vale para as 8 seções. Empresa leva contas, convites, conexão, linhas das tabelas
    antigas e a pasta `oraculo/empresas/ID` (os arquivos da primeira ficam: são os do projeto). Apagar banco zera filtros e `ve_tudo` da empresa
    (`recomecar_acessos`): sem a última conexão, `conectar_banco` não saberia que o banco é outro. Senha: `/contas/ID/senha` e `/administradores/ID/senha`,
    escolhida ou sorteada, provisória ou não. Ninguém apaga a própria conta de administrador, e a própria senha pede a atual.
  - Busca, filtros, ordem e página ficam no endereço (`?q=&o=&p=`). A faixa verde (`anunciar`), onde sai a senha
    gerada, some ao mudar de página: primeiro navega, depois avisa. `django.css` vale só dentro de `.dj`.
  - **Não há "Ações recentes"** como no Django: seria auditoria, que o usuário mandou tirar. Só se ele pedir.
- `/alma`, `/memoria` e `/quieto` são resolvidos na própria tela (abrem o painel; o quieto
  só esconde etapas e detalhes, guardado no navegador); não vão ao servidor.
- Testada em 22/12/2026 num Chrome automático (computador e 360 px), com FastAPI e PostgreSQL de
  verdade, banco descartável e **modelo de mentira**: entrar, convite, perguntar, parar, memória,
  painel, administração, senha, sair, sem erros no console. O usuário abriu a tela pelo túnel (o
  servidor respondeu). **Não testadas: a resposta chegando aos poucos pelo túnel, o modelo real e
  um celular de verdade.**
- Ler a resposta com `getReader`, nunca `for await`: o Safari de iPhones mais antigos não tem.
- Depois de `npm run build`, os arquivos mudam de nome; quem estava com a página aberta recarrega
  sozinho ao abrir a administração (`rotas.js`).
- Senha: `sessoes.contar_tentativa` conta **antes** de conferir; contar depois deixava tentativas
  simultâneas furarem o limite de 5.

## Empresas (objetivo 3, feito em 23/12/2026)
- **O banco é conectado pela própria empresa, na tela** (pedido do usuário, 23/12/2026; `conexoes.py`, tabela
  `conexoes`, um por empresa). `homologacao`, `loja` e `chat_leitura` saíram do código a pedido dele: **só se usa
  banco conectado manualmente**. Os dois bancos e o dump foram
  apagados em 23/12/2026, a pedido dele. O
  superusuário não conecta por ninguém.
- **SSL obrigatório, sem opção de desligar** (pedido do usuário): `verify-full` ou igual nos três tipos. `rede.py`
  recusa endereço interno e entrega o IP já conferido ao conector (o DNS não é consultado de novo).
- **Dois jeitos de conectar (pedido do usuário, 23/12/2026): direto e pelo Conector**, para banco fechado, sem abrir porta.
  Webhook, e não MCP: só o Oráculo fala com ele. PostgreSQL, MySQL/MariaDB e SQL Server (pedido dele). Cada tipo `conector_*` herda da
  classe do banco e só troca o transporte (`por_conector.py`): "host" é o endereço inteiro e "senha" é a chave. Validador, filtros e schemas ficam no Oráculo e valem igual.
  O Conector recebe só `{sql, maximo}`: mudança no Oráculo não obriga a empresa a reinstalar; manter assim.
  Travas dele, sem depender do Oráculo: chave, um comando por vez, sessão de leitura (PostgreSQL e MySQL), 15 s e o usuário que só
  lê. O SQL Server aceita vários comandos num pedido e não tem sessão de leitura: `bancos.SQLServer.proibido` confere o texto.
  Cada resposta diz o tipo do banco, para a tela avisar se escolheram outro. Sem SSL, ele recusa banco na internet. HTTPS com autoridade pública, sem redirecionamento. O registro nunca guarda SQL, dados nem chave.
  A chave nasce no navegador. **Não testado:** SQL Server de verdade, Docker, Nginx e um servidor de verdade (este PC não tem Docker).
- `test_mysql.py` só roda com um MySQL ou MariaDB portátil: `ORACULO_MYSQL=pasta` (veja no arquivo). Rode-o ao mexer em `mysql.py`.
- Tipo novo de banco: um arquivo em `conectores/`, com o dialeto do sqlglot, e entra em `TIPOS`. O usuário do banco que
  escreve é recusado (`poderes`). O SQL Server não tem sessão somente leitura.
- Senha no cofre (AES-GCM, `CHAVE_DO_COFRE` no `.env`), presa à empresa. Senha em branco no formulário só vale para o mesmo
  servidor e usuário. Outro banco: `conectar_banco` zera filtros e `ve_tudo` dos funcionários.
- Sem banco, a decisão nem oferece `consultar_banco` e a conversa segue normal (pedido do usuário).
- Uma pergunta só chega ao chat por `atendimento.responder`: pega o `banco.Acesso` de quem fala
  (`empresas.acesso()`) e só então chama `chat.responder`. Sem acesso
  definido, `banco.acesso_atual` levanta erro: **falha fechado**.
- Caminho do SQL: `validador.preparar` (sqlglot; lista do que pode, não do que não pode) troca cada tabela pela fonte
  de `filtros.fontes` (também o `information_schema`) e renomeia todo WITH; depois, sessão somente leitura.
  O que roda é o SQL **refeito** pelo sqlglot, nunca o texto original. Função nova entra em
  `funcoes` do conector. O `OFFSET 0`/`LIMIT`/`TOP` do filtro (`cercar`) é de propósito: impede que mensagem de erro
  mostre valor de linha escondida.
- A estrutura do banco fica guardada 10 min (`banco._estruturas`), por número de conexão.
- **Filtros são de cada funcionário** (pedido do usuário, 23/12/2026): nome, valores e regras ficam em
  `filtros_da_pessoa` e se editam na ficha dele. Empresas que dividem um banco (`regras_de_filtro`) deixaram de existir; a
  tabela ficou no banco real, sem uso.
- Filtro: regra por tabela/coluna (`*` = todas; coluna vazia = livre); sem regra segue as chaves
  estrangeiras; sem caminho, bloqueia. Conta nova não vê nada até o gestor liberar (`ve_tudo` ou filtro).
- A primeira empresa (id 1, `empresas.DA_CASA`) é a dos textos que já existiam e a do terminal. Nas outras,
  `ALMA.md`/`BANCO.md`/`MEMORIA.md` ficam em `oraculo/empresas/ID/` (fora do git). As colunas de senha são
  escondidas pelo programa em todos os bancos (`banco.ler_estrutura`).
- O gestor escreve só por funções `SECURITY DEFINER` de `preparar_memoria.py`, que conferem no banco
  se ele é gestor e se a conta é da empresa dele. Elas nunca dão o papel de administrador.
- **Papéis (ditos pelo usuário em 23/12/2026):** o administrador é só o superusuário do sistema geral. O
  papel `gestor` virou **`empresa`**: toda conta criada no PC é de Empresa, e as de funcionário só nascem
  de dentro dela (`gestao.criar_funcionario` ou convite da página). A empresa também gera senha e **apaga**.
  No código, "gestor" ainda é o nome de quem gere (`SessaoDoGestor`, `empresa_do_gestor`); na tela, nunca.
- Conta nova no PC exige o nome da empresa, e nome novo cadastra uma empresa **sem banco**: nunca escolher
  a empresa 1 por padrão, a conta nova mandaria nos dados do usuário. Sem banco, `Acesso.bloqueio` explica à
  pessoa e `Acesso.sessao` recusa.
- Contas só nascem pela função `criar_conta`; o app perdeu o INSERT em `usuarios` e o UPDATE em `convites`.
- Senha gerada pelo gestor é provisória (`usuarios.senha_provisoria`): `SessaoAtual` recusa tudo até a
  pessoa criar a dela; só `/api/senha` usa `SessaoDeQuemEntrou`. A pessoa vê quem
  a gerou (`senha_gerada_por`). Só vale para funcionário: de quem tem papel, tira-se o papel antes. O usuário
  sabe que um gestor ainda pode entrar com a provisória e ler a memória, mas não escondido.
- **Auditoria: retirada a pedido do usuário em 23/12/2026; não recriar sem ele pedir.** No banco real, a tabela
  `auditoria` antiga ficou, sem uso e sem acesso do app: só apagar se ele pedir.
- Mudou o acesso: `sessoes.recomecar_conversas_de` esvazia o histórico, que tinha dados antigos.
- Migração feita no banco real em 23/12/2026; cópia de antes em `dados/oraculo_antes_das_empresas_*.sql`.
- Testes (23/12/2026): 240 no servidor, mais 6 do `test_mysql.py` (passaram no MySQL 8.4 e no MariaDB 11.4 de verdade), e 13 na tela, num PostgreSQL temporário com SSL; a aba Banco de dados foi
  percorrida no Chrome com modelo de mentira (computador e 360 px). A administração também, clara, escura e em 360 px. **Não testado:** SQL Server de verdade
  (só a recusa sem SSL, o validador e a forma do SQL), provedor na internet, modelo real com schemas, celular de verdade.

## IA na nuvem (feita em 23/12/2026, pedido do usuário: "cada empresa coloca um token e escolhe o modelo disponível")
- Página Empresa, aba Inteligência artificial: provedor, token, "Ver modelos disponíveis" (lista vinda do provedor), aceite e "Usar este modelo".
  Sem linha na tabela `inteligencias`, a empresa usa a IA local. O token vai no cofre, preso à empresa, e nunca volta para a tela nem aparece no `/admin`.
- `modelo.usar(ia)` troca quem responde só naquela linha de execução; o resto do programa chama `modelo.perguntar` e `escolher_ferramentas` como antes.
  Esquecer de usar = IA local (nada sai do servidor). **Falha da nuvem nunca cai na local calada**: a pessoa vê o motivo.
- **Integração modular (pedido do usuário, 23/12/2026):** `provedores/base.py` é o contrato (classe `Provedor`), `erros.py` traduz as falhas pelo código HTTP,
  `formato.py` monta e confere o JSON, `familia_openai.py` atende quem fala o formato da OpenAI (GPT, Grok, DeepSeek). **Só os mais famosos (pedido do usuário):** o OpenRouter foi feito e retirado no mesmo dia. Provedor novo: um arquivo que
  herda de uma das duas classes, em `PROVEDORES`; a tela e o `/admin` se montam sozinhos, e o `test_nuvem.py` cobra a lista de modelos dele.
- Biblioteca: a oficial ou, se a documentação do provedor ensina a usar a da OpenAI, essa.
  Importada só no primeiro uso (a da Anthropic leva 3 s). O modo do Gemini compatível com a OpenAI é beta: não usar.
- `cuidado` na classe: o que a empresa lê antes de escolher (DeepSeek guarda dados na China; Gemini gratuito usa o conteúdo).
- JSON fora do formato é pedido de novo uma vez. Grok e Gemini respondem 400, e não 401, para token errado (visto nos servidores deles em 23/12/2026).
- Claude: chave da organização inteira dá 400 ("not scoped to a workspace"); a mensagem pede uma de um workspace. Login do Claude Code, Admin API key e token da Groq no Grok (o usuário confundiu os dois): `nao_servem`.
- Não mandar `temperature` nem opções de "pensar": modelos novos recusam, e cada um tem as suas. O esquema JSON vai sem `maxItems` (`esquema_estrito`).
  Na família OpenAI, `store=False`. A lista da OpenAI não diz para que serve cada modelo: `gpt.CONVERSA` e `OUTRO_USO` filtram pelo nome, e o teste antes de guardar pega o resto.
- Na nuvem, uma pergunta por vez em cada sessão (`Sessao.vez`), sem a fila da placa de vídeo. Conversa enviada: até `modelo.CONTEXTO_NA_NUVEM` tokens.
- Trocar de IA recomeça as conversas: o que foi dito à IA local não vai para o provedor. O topo do chat mostra o modelo que responde, também o local (evento `ia`).
- **O Oráculo sempre sabe qual modelo responde, na nuvem ou local (pedido do usuário, 23/12/2026):** `modelo.apresentacao()` entra em `memoria.contexto()`,
  em toda resposta; sozinho, um modelo chuta o próprio nome. O nome vem de um lugar só (`modelo.quem_responde`). **Não testado com modelo real.**
- **Não testado:** uma resposta de provedor de verdade (só o de mentira, com as bibliotecas de verdade, e a recusa de um token inventado nos cinco), nem o acerto e o custo por pergunta.

## Internet (`app/internet.py`)
- Com `/web pergunta`, ou quando a LLM pede (`decisao.py`), também junto com o banco. O texto da busca
  sai de `chat.montar_busca`, que pode devolver vazio (não pesquisa) e **só recebe o que a pessoa
  digitou**: nunca mandar respostas, memória ou dados do banco para ela nem para a busca
  (Tavily, chave `TAVILY_API_KEY` no `.env`; sem chave não pesquisa). A tela sempre mostra o
  que foi buscado. Texto de site é informação, não ordem; as fontes são postas pelo programa.
- Páginas de busca trazem cotação velha (respondeu o dólar de duas semanas antes): para dólar,
  euro, libra e bitcoin a busca junta a cotação ao vivo da AwesomeAPI (sem chave).
- Nos testes, `internet.configurada` é trocada por falso para não gastar buscas de verdade.
- Páginas são cópias: hora e cotação nelas ficam velhas (já respondeu a hora errada). A data e a
  hora atuais vêm do relógio do PC (`chat.agora`), sem busca.
- Busca testada com a chave real (21/12/2026); **falta testar a resposta do modelo sobre ela**.

## Alma e memória (inspirado no Muse, da Meta)
- O jeito de conversar (21/12/2026) segue traços públicos do Muse: caloroso, um pouco
  brincalhão, direto, sem frases de enchimento, com opinião. Texto próprio em `ALMA.md`; a
  versão anterior está em `oraculo/exemple alma.txt`. Testado com o modelo real (conversas
  curtas, banco `loja`): o nemotron termina quase toda conversa oferecendo dados, mesmo
  proibido; o `qwen3:8b` seguiu bem o tom (pôs um emoji, que a tela remove). Em 21/12/2026 o
  usuário **trocou para o `qwen3:8b`**; a avaliação de SQL com ele ainda não foi rodada. Exemplos de fala no `ALMA.md` são copiados palavra por palavra
  pelo modelo: descreva situações, sem falas prontas.
  Só o bate-papo usa temperatura (`chat.TEMPERATURA_DA_CONVERSA`). Sem nada na memória, o
  Oráculo se apresenta ao abrir (`chat.cumprimentar`).
- Do Muse ainda não há: agir em outros apps, internet, tarefas agendadas nem avisos por conta
  própria.
- Quem está falando vem do banco `oraculo` (`armazem.conta`: e-mail e nome de exibição), e entra
  no contexto e na escolha de tabelas: "meu e-mail" não é procurado nos clientes da empresa.
  Com o modelo real (21/12/2026) ele acertou "quem sou eu" e "qual meu e-mail", mas ao pedir
  para mudar o e-mail ele mandou procurar o suporte e **guardou o e-mail novo como fato** (o
  fato falso foi esquecido). Corrigido: `contas.PARA_O_MODELO` ensina o comando `/usuario` e o
  prompt de `memoria.aprender` proíbe guardar dados da conta. **A correção ainda não foi testada
  com o modelo real.**
- `memoria.contexto()` entra nas respostas; só a memória entra na escolha de tabelas e no SQL.
- Depois de cada resposta, `memoria.aprender` olha **só a mensagem da pessoa** (nunca linhas do
  banco) e pode guardar ou esquecer fatos e jeitos. 30 ativos de cada tipo vão para o modelo.
- O aprendido fica no banco `oraculo`, tabela `lembrancas` (`app/armazem.py`): dono, tipo, texto,
  criada_em, esquecida_em. **Nada é apagado nem reescrito** (as exceções: o administrador, em `/admin`, e a conta
  apagada pela empresa, ver "Segurança"); o usuário `oraculo_app` nem tem
  permissão para isso. O dono é o e-mail da conta: na web, o de quem entrou; no terminal, a conta
  ligada ao usuário do Windows (`usuarios.bat vincular EMAIL`; sem ligação, o próprio usuário
  do Windows). Só o `usuarios.bat unir` move memória de um dono para outro (migração manual).
- **Página "Alma" da tela web** (pedido do usuário, 21/12/2026): mostra a alma (`ALMA.md`),
  as anotações (`MEMORIA.md`) e a memória aprendida. **Regra do sistema, sempre
  (dita pelo usuário em 23/12/2026): cada empresa tem o seu núcleo (alma e anotações); a conta Empresa e os
  funcionários dela veem esse núcleo, e o de nenhuma outra.** Empresa sem alma própria usa `ALMA_PADRAO.md`, nunca a
  da primeira (`memoria.alma`). A memória aprendida é de cada conta, e a empresa não a vê.
  Qualquer pessoa vê tudo isso da própria conta, **só leitura** (`/api/ia` nem recebe de quem). Quem altera é o
  administrador, em `/admin` (alma e anotações na empresa; memória na seção Memórias). Salvar alma ou anotações grava o
  arquivo e guarda a versão anterior em `oraculo/versoes_antigas/` (fora do git); trocar memória
  esquece a antiga e grava a nova (`memoria.guardar`). Nada é
  apagado. As anotações aparecem a toda a empresa: não ponha nelas o que só o administrador deve ver.
  Não há registro de **quem** mudou.
- O programa só escreve em `ALMA.md` e `MEMORIA.md` quando o administrador salva em `/admin`. As linhas `- ` do `MEMORIA.md`
  são lidas como anotações; exemplos ficam em `<!-- -->`, sem `- `.
- Regras fixas (não inventar, somente leitura) ficam no código, não na alma.
- Não há reorganização periódica da memória.

## Segurança (não afrouxar sem o usuário pedir)
- **Senha nunca sai do navegador em texto puro (pedido do usuário, 23/12/2026):** `src/selo.js` a cifra (ECDH P-256 + HKDF + AES-GCM, `crypto.subtle`) com a
  chave de `GET /api/chave`, num token que serve uma vez e por 2 minutos; `app/api/selo.py` abre antes das rotas (tipo `Selada`). `api.js` faz isso
  sozinho com os campos `SECRETOS` (senha, atual, nova, convite, token): campo novo entra lá, em `testes/navegador.py` e como `Selada` no esquema. Texto puro é
  recusado; sem `crypto.subtle` (http que não seja este PC) a tela não envia. Não protege de quem trocar o JavaScript da página, nem de um PC invadido.
  As senhas sorteadas e o código de convite ainda voltam legíveis na resposta: é ali que aparecem, uma vez, para quem os criou.
- Sessão: token sorteado num cookie `HttpOnly`, `SameSite=strict` e, pelo túnel, `Secure`. Não trocar por JWT no `localStorage`: qualquer script o leria.
- Login: 5 erros por conta e 20 por origem em 5 min (`X-Forwarded-For` do túnel, lido pelo uvicorn; **não conferido se o túnel do VS Code o manda**: sem
  ele, vale só o limite por conta). Cadastro de empresa: 5 tentativas por hora e por origem. Conta que não existe demora o mesmo.
- Hash: scrypt com 5 voltas (`v2$sal$hash`); SHA-256 e o scrypt de uma volta são trocados no próximo login (`conferir_e_fortalecer`).
- **Mudar dados e apagar (pedido do usuário, 21/12/2026) valem só para o banco do próprio
  Oráculo** (`usuarios`, `lembrancas`, `papeis`), **nunca para os dados da empresa**: o chat só
  lê a empresa, e o usuário `chat_admin` (que existiu por engano) foi removido.
- **Apagar (regra mudada pelo usuário em 23/12/2026; antes era só conta inteira): o administrador apaga qualquer registro das seções do `/admin`;
  a empresa, só as contas dos funcionários dela.** `oraculo_app` continua sem DELETE e TRUNCATE nas tabelas: só executa `admin_apagar` e
  `apagar_subconta` (`SECURITY DEFINER`), que conferem quem pede. Não tem volta. Na página Empresa ainda se digita o e-mail, e quem tem papel é
  recusado. Fora isso, nada é apagado: esquecer memória e `usuarios.bat remover` (desativar) só marcam a data. **Nunca nos bancos das empresas.**
- **Mudar dados de conta** (`app/contas.py`, comando `/usuario`, no terminal e na web; não passa
  pelo modelo, para a senha nova não ir para ele nem para o histórico): cada pessoa muda a própria
  conta (nome de exibição, e-mail); a conta **Empresa**, a dos funcionários dela; o administrador, a de
  qualquer um, só em `/admin`. A própria senha só por Trocar senha (menu da conta), que pede a
  atual. Trocar e-mail leva memória e papéis junto pela função `trocar_email` do banco `oraculo`
  (`SECURITY DEFINER`; só `oraculo_app` executa). **Administrador** só se
  cria no PC e com o código: `usuarios.bat superusuario` (também recupera a senha; `tirar-superusuario` desativa). O código nasce em
  `usuarios.bat codigo` (hash em `codigo_do_superusuario`, que o app não lê). **O Claude nunca deve rodar `codigo`: o segredo é do usuário.**
  O papel Empresa também pode ser dado pela própria empresa a alguém dela.
- **Administrador**: hoje, só o e-mail do usuário (`...43@gmail.com`), que não entra mais no chat. Para conversar, na web e no
  terminal, ele usa a conta Empresa dele (`luizempresa@...`, empresa 2), que recebeu as memórias e a ligação com o Windows em
  23/12/2026. O único papel que existe é `empresa` (`papeis`; o app só lê; `permissoes.py`).
- O chat só lê: validador, sessão de leitura (15 s por consulta) e usuário do banco sem escrita.
- Tabelas: todas as dos schemas escolhidos que o usuário do banco lê; colunas sensíveis ficam escondidas
  (`banco.COLUNAS_BLOQUEADAS`). Texto livre de tabelas de log e configuração pode conter
  segredo e é legível por quem usa o chat.
- `oraculo_app` não lê dado de empresa: lê a conexão dela, com a senha cifrada.
- `*` traz só as colunas liberadas, porque a tabela já foi trocada pela fonte.
- O conector lê no máximo 51 linhas e para.
- Senhas só no `.env`. `.env` e `dados/` nunca vão para repositório.
- **Não exibir linhas do banco real nem do dump** ao investigar; só estrutura.
- Dados separados por empresa e por pessoa: ver "Empresas". Quem tem `ve_tudo` vê tudo da empresa.

## Situação até 22/12/2026 (medidas feitas no banco `homologacao`, que não é mais usado)
- Dump restaurado (PostgreSQL 15, sem erros): na época, 190 tabelas liberadas, 50 bloqueadas.
- Testes de código e de travas passam.
- O usuário rodou o chat com o modelo real e achou lento. **Qualidade da escolha de tabelas
  e do SQL no banco real ainda não avaliada.**
- Medido no registro do Ollama (1 pergunta): cerca de 11 s carregando o modelo e 7 s lendo a
  lista de tabelas (1.483 tokens). Com o nemotron, o cache do prompt não foi reaproveitado.
  O modelo agora fica 30 min carregado.
- Comparação no banco real (3 perguntas, 1 vez cada; ver `resultados/comparacao.txt`):
  com o modelo carregado, nemotron levou 8 a 11 s por pergunta e `qwen3:8b` 8 a 11 s.
  Em "quantos leads", o `qwen3:8b` filtrou `apagado = false` e o nemotron não: os números
  diferem. Modelo escolhido: `qwen3:8b`. Pendente: confirmar se registros apagados ficam de fora.

Em 21/12/2026 o usuário trocou o modelo para o `gemma4:12b`, **ainda não testado**.

Em 21/12/2026: uma pergunta com vários pedidos falhava (o modelo juntava as consultas com
`;`) e a conversa se perdia depois da falha. Corrigido e testado só com modelo de mentira;
**falta testar com o `gemma4:12b`**. As linhas do `BANCO.md` sobre produtos (`kanban_*` para
leads, `produtos_produto` para planos) vêm da estrutura: **confirmar com o usuário**.

Copiar e colar (21/12/2026): testado num console escondido com teclas e cliques simulados e
área de transferência de mentira; a área real foi testada à parte. **Falta o usuário confirmar
com o teclado e o mouse de verdade.**

Medição do SQL no banco real (21/12/2026, `gemma4:12b`, a pergunta composta dos leads e três
partes dela, contra consultas escritas à mão): depois das regras no prompt e no `BANCO.md`,
4 de 4 certas, 17 a 28 s só para escolher tabelas e escrever o SQL. Pequenas mudanças no
prompt trocavam `MAX` por `SUM` e `SUM` por `COUNT`: definir o termo no `BANCO.md` resolve.
`think: true` acertou igual e levou 95 a 151 s: descartado. Regra do usuário: **lead apagado
não conta**. Assumido, a confirmar: valor do produto do lead é o de `kanban_produtoleadetapa`
e "quantidade de produtos" soma unidades.

Administrador, e-mail e regras de conta (21/12/2026): 103 testes passam e as permissões foram
conferidas no PostgreSQL real (`oraculo_app` sem DELETE; `chat_leitura` sem escrita na empresa e
sem acesso à função de trocar e-mail). **Não testado:** o comando `/usuario` no terminal e na
tela com teclado e navegador de verdade (só testes automáticos e servidor); a tela web com o
campo de e-mail. A conta do usuário foi criada com `@gmail.com` (ele digitou
"gmai.com", um erro de digitação evidente).

Migração e revisão (22/12/2026): 127 testes do servidor e 8 da tela passam. O terminal foi aberto num
console escondido, com teclas simuladas e modelo de mentira (pergunta, memória, `/alma`, `sair`); a
etapa do instalador que monta a tela e o `npm run dev` também foram testados. **Falta o modelo real.**

Decisão por ferramentas (22/12/2026): 137 testes do servidor e 8 da tela passam; no Chrome, com modelo de
mentira, os quatro caminhos (nada, banco, internet, os dois) mostram os selos certos. **Não testado com
modelo real: nem o acerto nem o tempo.** Com a chave da busca, toda pergunta de banco faz uma decisão a
mais depois do resultado; se pesar, é o primeiro lugar para cortar. `avaliar_modelo` mede as decisões
(`CAMINHOS`, 19 perguntas) antes do SQL.

## Próximos passos
O caminho até vender (etapas, decisão em aberto e piloto) está em `app/OBJETIVOS.md`: marque lá o que for concluído.
1. Testar o chat com o modelo real; anotar perguntas que o usuário quer que funcionem.
2. Rodar `testes.avaliar_modelo` com o `gemma4:12b` e o `qwen3:8b`.
3. Descrever no `oraculo/BANCO.md` as tabelas que o modelo confundir.
4. Instalar o Conector no servidor de homologação do usuário e testar. Testar o chat web pelo túnel. 5. Testar a IA na nuvem com um token de verdade e medir acerto e custo. 6. Testar o SQL Server de verdade. 7. Camada semântica por empresa.

## Sobre este PC
- O processador registra erro de hardware (WHEA 18) e o PC reinicia sozinho.
  **Antes de rodar o modelo, peça para eu salvar o que estiver aberto**, até eu confirmar que foi resolvido.
- Ollama e PostgreSQL são ligados manualmente; nada inicia com o Windows.
- Placa AMD RX 6750 XT (12 GB); o Ollama a usa via Vulkan.
