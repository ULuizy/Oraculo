# Instruções para o Claude neste projeto

## Manter a documentação atualizada
Ao mudar estrutura, comandos, decisões, o que foi testado ou próximos passos, atualize este
arquivo na mesma tarefa. `README.md` (uso, modelos, limitações) e `FERRAMENTAS.md`
(programas, bibliotecas, versões) são para pessoas: mantenha-os coerentes e confira na fonte
antes de mudar dados de modelos ou preços.

## O projeto
Assistente em português que conversa sobre qualquer assunto (como um GPT) e **consulta o
banco sempre que a pergunta pedir dados da empresa**.
Fase atual: protótipo no PC, no terminal. Depois: servidor na nuvem e chat pela web.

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
app/       chat.py (fluxo), modelo.py (LLM), banco.py, internet.py, memoria.py, armazem.py, janela.py, tela.py,
           web.py (servidor HTTP), usuarios.py (login), ...
oraculo/   ALMA.md (personalidade), MEMORIA.md (anotações à mão; pessoal, fora do repositório)
scripts/   instalar.py, preparar_banco.py (cluster, dump, permissões),
           preparar_memoria.py (banco "oraculo"), criar_banco.py ("loja"), usuarios.py
testes/    test_fluxo.py, test_web.py, test_seguranca.py, avaliar_modelo.py
dados/     dump, cluster pg/, acesso_do_chat.txt   (sensível)
postgres/  PostgreSQL 15.20 portátil        .venv/  bibliotecas
instalar.bat, iniciar.bat, parar.bat, web.bat, usuarios.bat, requirements.txt
E:\Frontend Oraculo\  tela web (index.html, estilo.css, chat.js); fora deste repositório
```

## Comandos (em `E:\llm`; sempre o Python da `.venv`)
- `iniciar.bat` / `parar.bat`
- `instalar.bat` (idempotente): `.venv`, bibliotecas, modelo, banco e o comando `oraculo`.
  Python, Ollama, PostgreSQL portátil e dump são postos à mão. Testado neste PC e numa pasta
  vazia (até apontar o que falta); **não testado num PC novo de verdade**
- `oraculo` (de qualquer pasta): atalho em `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`,
  criado pelo instalador, que chama o `iniciar.bat`
- `.venv\Scripts\python -m unittest`
- `.venv\Scripts\python -m testes.avaliar_modelo [modelo]`
- `.venv\Scripts\python -m scripts.preparar_banco` (idempotente; refaz permissões)
- `.venv\Scripts\python -m scripts.preparar_memoria` (idempotente; nada é apagado)

## Como o chat funciona
1. O modelo vê os nomes das tabelas e escolhe até 5, ou nenhuma (conversa comum).
2. Recebe a descrição delas e das vizinhas por chave estrangeira e escreve o SQL.
3. O programa executa; com erro, tenta mais uma vez.
4. O modelo redige a resposta (streaming). Contexto: 8.192 tokens.

Visual próprio (nome ORÁCULO, violeta e turquesa). `janela.py` (prompt_toolkit): tela
separada, conversa rolável (roda, PageUp/PageDown, F2 para copiar) e caixa fixa no rodapé;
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
- `app/web.py` (biblioteca padrão) escuta só em `127.0.0.1:8050`, entrega a tela e responde em
  linhas JSON (etapa, sql, aviso, texto, fim, memoria, erro). Reaproveita `chat.responder`.
- Login por usuário e senha; o banco guarda só o hash (scrypt com sal; SHA-256 nas contas
  antigas). Conta nova: convite (`usuarios.bat convite`, 1 pessoa, 7 dias) ou
  `usuarios.bat criar`. **Nunca abrir cadastro sem convite**: o link é público. A pessoa troca a
  própria senha na tela; `oraculo_app` não remove usuário nem cria convite. 5 senhas erradas
  bloqueiam o nome por 5 min (qualquer um pode provocar isso). Sessões ficam na memória do
  servidor (12 h). Memória por usuário (`armazem.como`).
- Na tela, todo texto entra por `textContent` e a CSP só permite arquivos próprios: não usar
  CDN, fonte externa nem `style=""` no HTML.
- Visual em **pixel art** (pedido do usuário): sem cantos redondos, desenhos em quadrados e
  fonte VT323 local (`fonte.ttf`, licença OFL em `fonte-licenca.txt`), servida pelo `web.py`.
- Toda resposta HTTP informa onde termina (tamanho ou pedaços): sem isso o túnel trava.
- Testada com dados de mentira e fotos no Edge. **Não testada com o modelo real nem pelo túnel.**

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
- `memoria.contexto()` entra nas respostas; só a memória entra na escolha de tabelas e no SQL.
- Depois de cada resposta, `memoria.aprender` olha **só a mensagem da pessoa** (nunca linhas do
  banco) e pode guardar ou esquecer fatos e jeitos. 30 ativos de cada tipo vão para o modelo.
- O aprendido fica no banco `oraculo`, tabela `lembrancas` (`app/armazem.py`): dono, tipo, texto,
  criada_em, esquecida_em. **Nada é apagado nem reescrito**; o usuário `oraculo_app` nem tem
  permissão para isso. O dono é o usuário do Windows (`armazem.dono`, onde o login vai entrar).
- O programa **não escreve** em `ALMA.md` nem em `MEMORIA.md`. As linhas `- ` do `MEMORIA.md`
  são lidas como anotações; exemplos ficam em `<!-- -->`, sem `- `.
- Regras fixas (não inventar, somente leitura) ficam no código, não na alma.
- Não há reorganização periódica da memória. `MEMORIA.md` ainda é um só para todos: com vários
  usuários, deve virar regras da empresa.

## Segurança (não afrouxar sem o usuário pedir)
- O chat entra como `chat_leitura`: SELECT por coluna, somente leitura, limite de 15 s.
- Bloqueios definidos em `scripts/preparar_banco.py`. Depois de mudar, rodar o script e os testes.
- `chat_leitura` não lê a memória, e `oraculo_app` não lê os dados da empresa.
- Senhas só no `.env`. `.env` e `dados/` nunca vão para repositório.
- **Não exibir linhas do banco real nem do dump** ao investigar; só estrutura.
- A web já tem login, mas **não separa os dados**: quem entra vê tudo o que o chat lê. Pendente:
  separar por cliente/usuário antes de dar acesso a quem não pode ver tudo.

## Situação atual (21/12/2026)
- Dump restaurado (PostgreSQL 15, sem erros): 190 tabelas liberadas, 50 bloqueadas.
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

## Próximos passos
1. Testar o chat com o modelo real; anotar perguntas que o usuário quer que funcionem.
2. Rodar `testes.avaliar_modelo` com o `gemma4:12b` e o `qwen3:8b`.
3. Descrever no prompt as tabelas que o modelo confundir.
4. Testar o chat web pelo túnel; separar os dados por cliente. 5. Nuvem.

## Sobre este PC
- O processador registra erro de hardware (WHEA 18) e o PC reinicia sozinho.
  **Antes de rodar o modelo, peça para eu salvar o que estiver aberto**, até eu confirmar que foi resolvido.
- Ollama e PostgreSQL são ligados manualmente; nada inicia com o Windows.
- Placa AMD RX 6750 XT (12 GB); o Ollama a usa via Vulkan.
