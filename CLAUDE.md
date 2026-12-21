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
app/       chat.py (fluxo), modelo.py (LLM), banco.py, memoria.py, armazem.py, janela.py, tela.py, ...
oraculo/   ALMA.md (personalidade), MEMORIA.md (anotações à mão; pessoal, fora do repositório)
scripts/   instalar.py, preparar_banco.py (cluster, dump, permissões),
           preparar_memoria.py (banco "oraculo"), criar_banco.py ("loja")
testes/    test_fluxo.py, test_seguranca.py, avaliar_modelo.py
dados/     dump, cluster pg/, acesso_do_chat.txt   (sensível)
postgres/  PostgreSQL 15.20 portátil        .venv/  bibliotecas
instalar.bat, iniciar.bat, parar.bat, requirements.txt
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
- Pendente antes de ter outros usuários: separar os dados por cliente/usuário e ter login.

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

## Próximos passos
1. Testar o chat com o modelo real; anotar perguntas que o usuário quer que funcionem.
2. Rodar `testes.avaliar_modelo` com o `qwen3:8b`.
3. Descrever no prompt as tabelas que o modelo confundir.
4. Chat pela web, login e separação de dados. 5. Nuvem.

## Sobre este PC
- O processador registra erro de hardware (WHEA 18) e o PC reinicia sozinho.
  **Antes de rodar o modelo, peça para eu salvar o que estiver aberto**, até eu confirmar que foi resolvido.
- Ollama e PostgreSQL são ligados manualmente; nada inicia com o Windows.
- Placa AMD RX 6750 XT (12 GB); o Ollama a usa via Vulkan.
