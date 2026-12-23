# Instruções para o Claude neste projeto

## Manter a documentação atualizada
Ao mudar estrutura, comandos, decisões, o que foi testado ou próximos passos, atualize este
arquivo na mesma tarefa. `README.md` (uso, modelos, limitações) e `FERRAMENTAS.md`
(programas, bibliotecas, versões) são para pessoas: mantenha-os coerentes e confira na fonte
antes de mudar dados de modelos ou preços.

## O projeto
Assistente em português que conversa sobre qualquer assunto (como um GPT) e **consulta o
banco sempre que a pergunta pedir dados da empresa**.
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
- Biblioteca padrão primeiro; dependência nova exige motivo e entra no `requirements.txt`.

## Estrutura
```
app/config.py
app/nucleo/    chat.py (fluxo), modelo.py (LLM), banco.py, internet.py, memoria.py, armazem.py,
               usuarios.py (login), contas.py (/usuario), permissoes.py, administracao.py, servicos.py
app/terminal/  conversa.py (laço e comandos), janela.py, tela.py, monitor.py, area_de_transferencia.py
app/api/       aplicacao.py (monta o FastAPI), rotas/ (conta, conversa, ia, administracao), sessoes.py,
               esquemas.py (Pydantic), transmissao.py (resposta aos poucos), protecao.py (CSP, limites)
               nucleo não importa terminal nem api
oraculo/   ALMA.md (personalidade), BANCO.md (o que são as tabelas que o modelo confunde),
           MEMORIA.md (anotações à mão; pessoal, fora do repositório)
scripts/   instalar.py, preparar_banco.py (cluster, dump, permissões),
           preparar_memoria.py (banco "oraculo"), criar_banco.py ("loja"), usuarios.py
testes/    test_fluxo.py, test_api.py, test_seguranca.py, avaliar_modelo.py
dados/     dump, cluster pg/, acesso_do_chat.txt   (sensível)
postgres/  PostgreSQL 15.20 portátil        .venv/  bibliotecas
instalar.bat, iniciar.bat, parar.bat, web.bat, usuarios.bat, requirements.txt
E:\Frontend Oraculo\  tela web em Vue 3 + Vite, outro repositório: src/paginas, src/componentes (admin/),
           src/estado (dados divididos), src/alma (íris e céu), src/estilos, testes/. O servidor entrega dist/
```

## Comandos (em `E:\llm`; sempre o Python da `.venv`)
- `iniciar.bat` / `parar.bat`
- `instalar.bat` (idempotente): `.venv`, bibliotecas, modelo, banco e o comando `oraculo`.
  Python, Ollama, PostgreSQL portátil e dump são postos à mão. Testado neste PC e numa pasta
  vazia (até apontar o que falta); **não testado num PC novo de verdade**
- `oraculo` (de qualquer pasta): atalho em `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`,
  criado pelo instalador, que chama o `iniciar.bat`
- `web.bat`: servidor web (`-m app.api`), porta 8050
- Em `E:\Frontend Oraculo`: `npm run build` (**obrigatório depois de mudar a tela**), `npm run dev`, `npm test`
- `.venv\Scripts\python -m unittest`
- `.venv\Scripts\python -m testes.avaliar_modelo [modelo]`
- `.venv\Scripts\python -m scripts.preparar_banco` (idempotente; refaz permissões)
- `.venv\Scripts\python -m scripts.preparar_memoria` (idempotente; nada é apagado)

## Como o chat funciona
1. O modelo vê os nomes das tabelas e o `oraculo/BANCO.md` e escolhe até 5, ou nenhuma
   (conversa comum).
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
- Permissão nas rotas: `SessaoAtual` e `SessaoDoAdministrador` (`sessoes.py`). Rota nova usa uma delas.
  Só `/api/eu` responde 200 com `null` sem login: um 401 ali aparecia como erro no console.
- Login por **e-mail** e senha (pedido do usuário, 21/12/2026); o banco guarda só o hash (scrypt
  com sal; SHA-256 nas contas antigas). Contas antigas com nome simples (`camila`) continuam
  entrando até ganharem e-mail (`usuarios.bat unir camila EMAIL`). Conta nova: convite
  (`usuarios.bat convite`, 1 pessoa, 7 dias) ou `usuarios.bat criar EMAIL`. **Nunca abrir
  cadastro sem convite**: o link é público. Dados de conta: ver "Segurança" (comando `/usuario`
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
  céu (`ceu.js`) é uma imagem desenhada uma vez por tamanho de tela; só a íris principal se mexe,
  a 30 quadros por segundo; ondas e pontos de luz (`efeitos.js`) existem por um ou dois segundos.
  A íris viaja entre as telas (View Transitions, `transicao.js`; só ela é fotografada,
  senão a página não aceita cliques durante a viagem), borda que acende no mouse (`luz.js`) e texto
  que acende ao chegar. Intensidade: `AJUSTES` em `src/alma/ajustes.js`. Com movimento reduzido no
  sistema (o Windows do usuário está assim) ela fica só um pouco mais lenta
  (`AJUSTES.calmaReduzida`), **nunca congelada**: congelada parecia travada. O usuário pediu
  movimento mais rápido e mais vida: o olho passeia sozinho quando o mouse para, olha para a
  caixa enquanto a pessoa digita, pisca, e os anéis acompanham o olhar. Com a aba
  escondida, a animação para.
- **Desempenho é exigência do usuário (22/12/2026): front e back leves.** Placa de vídeo com a conversa
  aberta: de 12,6% para 0,6% (medida num Chrome de teste). Não voltar atrás: nada de céu animado, de
  `backdrop-filter`, de animação CSS sem fim (só o cursor e o "pensando", enquanto responde) nem de
  variável CSS no `html` a cada quadro; no motor da alma, medir tudo antes de mexer. Mudou o visual?
  Meça de novo.
- **Nunca `localhost` no código, use `config.ESTE_PC`:** o Windows tenta antes o IPv6, onde o Ollama não
  escuta, e cada chamada ao modelo perdia 2 s. As medidas de tempo antigas deste arquivo incluem isso.
- O banco `oraculo` reaproveita até 4 conexões (`armazem.conexao`); abrir uma nova custava 27 ms por
  consulta. Antes de remover o banco num teste: `armazem.fechar_conexoes()`.
- O painel é lido logo ao entrar e abre na hora; cada pedido pelo túnel custa cerca de 0,45 s.
- Conexão pelo túnel: o servidor manda um evento `vivo` a cada 10 s de silêncio (a tela ignora) e só
  fecha conexão parada depois de 120 s. **O efeito no túnel de verdade não foi medido.**
- Só sinais reais: selo "Consultou o banco" (evento `sql`), âmbar "Respondendo sem consultar o
  banco" (o `aviso`), "Pesquisou na internet"; clarão dourado quando chega `memoria`.
  **Não há sinal de "veio da memória"** nem data de alteração da alma: não foram inventados.
- Painel "Núcleo" (alma e memória; o usuário não gostou do primeiro, de grimório, e pediu
  "futurista e orgânico"): seções do `ALMA.md`/`MEMORIA.md` viram fragmentos numa veia de luz
  (`secoes()` em `src/texto.js`), memórias viram cápsulas que dissolvem ao esquecer, fundo de
  membrana. Quando chega o evento `memoria` com o painel aberto, ele recarrega sozinho.
- Navegação (pedido do usuário, 21/12/2026): trilho fino à esquerda (`TrilhoLateral.vue`) com Alma e
  Memória (o painel abre colado nele; clicar de novo fecha) e, embaixo, a inicial da conta, que
  abre Trocar senha e Sair. O topo só tem a marca. No celular o trilho vira gaveta (botão ☰).
- **Tela de administração** (`/admin`, pedido do usuário em 21/12/2026, "tipo o admin do Django"):
  contas (ativas e desativadas) com busca, filtros e ordem; ficha com nome, e-mail, senha gerada
  (mostrada uma vez, nunca para a própria conta), papéis com histórico e memória com as
  esquecidas; convites sem o código. Rotas `/api/admin`, `/api/admin/conta`, `/api/admin/mudar`,
  todas conferem `MUDAR_USUARIOS`; mudar usa `contas.mudar` (as mesmas regras do `/usuario`) e a
  memória usa `/api/ia/memoria`. Nunca seleciona o hash da senha. Apagar conta: ver
  "Segurança" (`/api/admin/apagar`). Desativar, criar convite e dar papel seguem só no PC (a aba "Só no PC" mostra os comandos).
  "Sessão aberta" é sessão não vencida no servidor, não "online". As conversas não aparecem
  porque não são guardadas.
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

## Internet (`app/internet.py`)
- Com `/web pergunta`, ou sozinho: só quando nada foi consultado no banco,
  `chat.decidir_pesquisa` monta a busca (pedido do usuário). Ela **só recebe o que a pessoa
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
  criada_em, esquecida_em. **Nada é apagado nem reescrito** (a única exceção é apagar a
  conta inteira, ver "Segurança"); o usuário `oraculo_app` nem tem
  permissão para isso. O dono é o e-mail da conta: na web, o de quem entrou; no terminal, a conta
  ligada ao usuário do Windows (`usuarios.bat vincular EMAIL`; sem ligação, o próprio usuário
  do Windows). Só o `usuarios.bat unir` move memória de um dono para outro (migração manual).
- **Página "Alma" da tela web** (pedido do usuário, 21/12/2026): mostra a alma (`ALMA.md`),
  as anotações (`MEMORIA.md`) e a memória aprendida. **Alma e anotações são únicas** (as que já
  existem no projeto, iguais para todas as pessoas); a memória aprendida é de cada conta.
  Qualquer pessoa vê tudo isso da própria conta; só o administrador (ferramenta `EDITAR_IA`) vê
  a memória de outros e altera alma, anotações e memória. O servidor confere em toda rota
  (`/api/ia`, `/api/ia/texto`, `/api/ia/memoria`), não a tela. Salvar alma ou anotações grava o
  arquivo e guarda a versão anterior em `oraculo/versoes_antigas/` (fora do git); memória:
  incluir, trocar (esquece a antiga e grava a nova) e esquecer, pelo `memoria.guardar`. Nada é
  apagado. As anotações aparecem a todos: não ponha nelas o que só o administrador deve ver.
  Não há registro de **quem** mudou.
- O programa só escreve em `ALMA.md` e `MEMORIA.md` quando o administrador salva pela página Alma. As linhas `- ` do `MEMORIA.md`
  são lidas como anotações; exemplos ficam em `<!-- -->`, sem `- `.
- Regras fixas (não inventar, somente leitura) ficam no código, não na alma.
- Não há reorganização periódica da memória. `MEMORIA.md` ainda é um só para todos: com vários
  usuários, deve virar regras da empresa.

## Segurança (não afrouxar sem o usuário pedir)
- **Mudar dados e apagar (pedido do usuário, 21/12/2026) valem só para o banco do próprio
  Oráculo** (`usuarios`, `lembrancas`, `papeis`), **nunca para os dados da empresa**: o chat só
  lê a empresa, e o usuário `chat_admin` (que existiu por engano) foi removido.
- **Apagar: só uma conta inteira, só o administrador, só pela tela de administração** (pedido
  do usuário em 21/12/2026, depois de avisado de que a regra antiga era "nunca"). `oraculo_app`
  continua sem DELETE e TRUNCATE nas tabelas: só executa a função `apagar_conta` (`SECURITY
  DEFINER`), que tira a conta, a memória dela (também as esquecidas), os papéis e o e-mail dos
  convites. `contas.apagar` exige o e-mail digitado, recusa a própria conta e quem tem papel
  (senão viraria jeito de tirar papel pela web). Não tem volta. Fora isso, nada é apagado:
  esquecer memória e `usuarios.bat remover` (desativar) só marcam a data.
- **Mudar dados de conta** (`app/contas.py`, comando `/usuario`, no terminal e na web; não passa
  pelo modelo, para a senha nova não ir para ele nem para o histórico): cada pessoa muda a própria
  conta (nome de exibição, e-mail); o **administrador** muda a de qualquer um, e só ele redefine
  a senha de outro (gerada e mostrada uma vez). A própria senha só por Trocar senha (menu da conta), que pede a
  atual. Trocar e-mail leva memória e papéis junto pela função `trocar_email` do banco `oraculo`
  (`SECURITY DEFINER`; só `oraculo_app` executa). **Papéis** (quem é administrador) só se
  concedem no PC: `usuarios.bat permitir`; nem o administrador promove alguém pelo chat.
- **Administrador**: uma conta só, a do e-mail do usuário (as antigas `luiz` e `luizh` foram
  unidas), usada na web e no terminal. Papéis na tabela `papeis`; o app só lê. Ferramentas e
  papéis em `app/permissoes.py` (o administrador recebe também as futuras).
- O chat entra como `chat_leitura`: SELECT por coluna, somente leitura, limite de 15 s.
- Tabelas (pedido do usuário em 21/12/2026): **todas liberadas, em qualquer banco**, menos as de
  `tabelas_bloqueadas.txt`. O arquivo tem, comentadas, as que eram bloqueadas antes. Colunas
  sensíveis continuam bloqueadas em `scripts/preparar_banco.py`. Depois de mudar, ou de criar
  tabelas, rodar o script e os testes. Texto livre de tabelas de log e configuração pode conter
  segredo e agora é legível por quem usa o chat.
- `chat_leitura` não lê a memória, e `oraculo_app` não lê os dados da empresa.
- A permissão é por coluna, então `SELECT *` era recusado. Só quando o banco recusa,
  `banco.consultar` troca `apelido.*` pelas colunas liberadas (mantém índices e `GROUP BY` pela
  chave); para `*` sem nome, usa uma CTE `NOT MATERIALIZED` por tabela. `*` omite as bloqueadas.
- Toda consulta é envolvida em `SELECT * FROM (...) LIMIT 51`: o banco para cedo e só essas
  linhas são transmitidas.
- Senhas só no `.env`. `.env` e `dados/` nunca vão para repositório.
- **Não exibir linhas do banco real nem do dump** ao investigar; só estrutura.
- A web já tem login, mas **não separa os dados**: quem entra vê tudo o que o chat lê. Pendente:
  separar por cliente/usuário antes de dar acesso a quem não pode ver tudo.

## Situação atual (21/12/2026)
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

## Próximos passos
1. Testar o chat com o modelo real; anotar perguntas que o usuário quer que funcionem.
2. Rodar `testes.avaliar_modelo` com o `gemma4:12b` e o `qwen3:8b`.
3. Descrever no `oraculo/BANCO.md` as tabelas que o modelo confundir.
4. Testar o chat web pelo túnel; separar os dados por cliente. 5. Nuvem.

## Sobre este PC
- O processador registra erro de hardware (WHEA 18) e o PC reinicia sozinho.
  **Antes de rodar o modelo, peça para eu salvar o que estiver aberto**, até eu confirmar que foi resolvido.
- Ollama e PostgreSQL são ligados manualmente; nada inicia com o Windows.
- Placa AMD RX 6750 XT (12 GB); o Ollama a usa via Vulkan.
