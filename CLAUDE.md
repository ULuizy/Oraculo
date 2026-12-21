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
app/       chat.py (fluxo), modelo.py (LLM), banco.py, memoria.py, janela.py, tela.py, ...
oraculo/   ALMA.md (personalidade), MEMORIA.md (aprendido; pessoal, fora do repositório)
scripts/   preparar_banco.py (cluster, dump, permissões), criar_banco.py (banco "loja")
testes/    test_fluxo.py, test_seguranca.py, avaliar_modelo.py
dados/     dump, cluster pg/, acesso_do_chat.txt   (sensível)
postgres/  PostgreSQL 15.20 portátil        .venv/  bibliotecas
iniciar.bat, parar.bat, requirements.txt
```

## Comandos (em `E:\llm`; sempre o Python da `.venv`)
- `iniciar.bat` / `parar.bat`
- `.venv\Scripts\python -m unittest`
- `.venv\Scripts\python -m testes.avaliar_modelo [modelo]`
- `.venv\Scripts\python -m scripts.preparar_banco` (idempotente; refaz permissões)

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
real da função. Perguntas sobre a estrutura do banco usam `banco.CATALOGO`.
O modelo carrega em segundo plano ao abrir; a barra mostra iniciando, pronto ou fora da memória.

## Alma e memória (inspirado no Muse, da Meta)
- `memoria.contexto()` entra nas respostas; só a memória entra na escolha de tabelas e no SQL.
- Depois de cada resposta, `memoria.aprender` olha **só a mensagem da pessoa** (nunca linhas do
  banco) e pode guardar, esquecer ou acrescentar um jeito no fim da alma. 30 itens por arquivo.
- Regras fixas (não inventar, somente leitura) ficam no código, não na alma.
- Não há reorganização periódica da memória. Com vários usuários, cada um precisará da sua.

## Segurança (não afrouxar sem o usuário pedir)
- O chat entra como `chat_leitura`: SELECT por coluna, somente leitura, limite de 15 s.
- Bloqueios definidos em `scripts/preparar_banco.py`. Depois de mudar, rodar o script e os testes.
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
  diferem. Pendente: usuário decidir o modelo e confirmar se registros apagados ficam de fora.

## Próximos passos
1. Testar o chat com o modelo real; anotar perguntas que o usuário quer que funcionem.
2. Avaliar `nemotron-3.5-bolt:e4b` contra `qwen3:8b`.
3. Descrever no prompt as tabelas que o modelo confundir.
4. Chat pela web, login e separação de dados. 5. Nuvem.

## Sobre este PC
- O processador registra erro de hardware (WHEA 18) e o PC reinicia sozinho.
  **Antes de rodar o modelo, peça para eu salvar o que estiver aberto**, até eu confirmar que foi resolvido.
- Ollama e PostgreSQL são ligados manualmente; nada inicia com o Windows.
- Placa AMD RX 6750 XT (12 GB); o Ollama a usa via Vulkan.
