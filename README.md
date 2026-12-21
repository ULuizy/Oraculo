# Chat com banco de dados

Um assistente que conversa em português sobre qualquer assunto e, quando a pergunta pede
dados da empresa, consulta o banco antes de responder. Roda no próprio computador.

```
pergunta → precisa do banco?
             não → o modelo responde direto
             sim → escolhe tabelas → escreve o SQL → banco → resposta
```

## Como usar

- **Iniciar:** dois cliques em `iniciar.bat` (liga o PostgreSQL e o Ollama e abre o chat).
- **Sair do chat:** digite `sair`.
- **Desligar:** dois cliques em `parar.bat`.

No alto fica o logo do ORÁCULO; embaixo, a caixa de texto com o modelo em uso e se ele
está iniciando, pronto ou fora da memória. A tela mostra cada passo da IA, inclusive o SQL usado. Se aparecer *"Respondendo sem
consultar o banco"*, a resposta **não** vem dos seus dados.

## Instalar do zero

```powershell
ollama pull nemotron-3.5-bolt:e4b
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
# PostgreSQL 15 portátil (zip da EDB) extraído em postgres\pgsql
.venv\Scripts\python -m scripts.preparar_banco   # precisa do dump em dados\
.venv\Scripts\python -m scripts.criar_banco      # banco de exemplo "loja"
```

Versões e licenças: [FERRAMENTAS.md](FERRAMENTAS.md).

## Testes

| Comando (em `E:\llm`) | O que faz | Precisa de |
|---|---|---|
| `.venv\Scripts\python -m unittest` | testa o código e as travas do banco | PostgreSQL, só para as travas |
| `.venv\Scripts\python -m testes.avaliar_modelo` | 14 perguntas sobre o banco `loja` | Ollama e PostgreSQL |
| `.venv\Scripts\python -m testes.avaliar_modelo qwen3:8b` | o mesmo com outro modelo | idem |

## Pastas

| Pasta | Conteúdo |
|---|---|
| `app/` | o chat: `chat.py` (fluxo), `modelo.py` (IA), `banco.py`, `tela.py`, `config.py` |
| `scripts/` | preparar o banco real e o de exemplo |
| `testes/` | testes do código, das travas e avaliação do modelo |
| `dados/` | dump, bancos e relatório de acesso (dados sensíveis) |
| `postgres/`, `.venv/` | PostgreSQL e bibliotecas do projeto |

## O que o chat pode ler

190 tabelas do banco `homologacao`. Ficam bloqueados: senhas, tokens, chaves de API,
credenciais, CPF, RG, campos JSON, tabelas de log, sessão, permissão e configuração.
A lista exata está em `dados/acesso_do_chat.txt`. Quem bloqueia é o PostgreSQL.

> **Atenção antes de abrir para outras pessoas:** nomes, e-mails, telefones e mensagens
> continuam visíveis, e o chat **não separa os dados por cliente ou usuário**. Quem usar
> o chat pode ver registros de todos.

## Modelos

Consultado no [Ollama](https://ollama.com/library) em 21/12/2026. No banco real, os dois
primeiros da tabela foram comparados em 3 perguntas simples: tempos parecidos (8 a 11 s),
e só o `qwen3:8b` deixou os leads apagados fora da contagem.

| Modelo | Download | Bom para (segundo o fabricante) | Limitações |
|---|---|---|---|
| `nemotron-3.5-bolt:e4b` (em uso) | 7,9 GB | código, raciocínio, ferramentas | contou leads apagados no teste |
| `qwen3:8b` | 5,2 GB | uso geral, mais de 100 línguas | mais antigo; só texto |
| `qwen3.5:9b` | 6,6 a 7,6 GB | uso geral, 201 línguas | não testado |
| `gemma4:12b` | 7,7 a 8,0 GB | raciocínio e código | não testado |
| `mimo-v2.6` | 6,6 a 8,7 GB | código e agentes | não testado |
| `gpt-oss:20b` | 14 GB | raciocínio e ferramentas | não cabe inteiro em 12 GB |

Trocar de modelo: `ollama pull nome`, mudar `MODELO` em `app/modelo.py` (e em `parar.bat`)
e rodar a avaliação.

Alternativa paga por API, sem depender da placa: Claude Haiku 5.5 (a partir de US$ 0,10 /
US$ 0,50 por milhão de tokens), Sonnet 5.5 (US$ 2 / 10) e Opus 5.5 (US$ 4 / 20), conforme a
[página de modelos](https://platform.claude.com/docs/en/models/overview). Os dados enviados
saem do seu computador e o código precisa ser adaptado.

## Limitações

- O chat abre em uma tela separada: role com a roda do mouse ou PageUp/PageDown. Para
  copiar texto, aperte F2, selecione e tecle Enter. Não há barra de rolagem.
- É um modelo pequeno: não se compara ao GPT, pode inventar respostas e não acessa a internet.
- Pode escolher a tabela errada ou escrever uma consulta que roda e responde outra coisa.
- Lembra só das 3 últimas perguntas.
- Mostra no máximo 50 linhas por consulta; consultas acima de 15 segundos são canceladas.
- Os dados são a cópia do dump: não se atualizam sozinhos.

## Alma e memória
- `oraculo/ALMA.md`: quem o Oráculo é e como fala. Edite à vontade; vale na próxima pergunta.
- `oraculo/MEMORIA.md`: o que ele aprendeu sobre você. Edite ou apague linhas.
- No chat, `/alma` e `/memoria` mostram os dois. Pode dizer "lembre que..." ou "esqueça...".
- Depois de cada resposta há um passo a mais (o modelo decide o que guardar), então a próxima
  pergunta espera um pouco. Um modelo pequeno pode guardar coisa errada: confira de vez em quando.
