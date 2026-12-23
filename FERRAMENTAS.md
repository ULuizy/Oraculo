# Tudo o que o projeto usa

## Programas
| Programa | Versão | Para quê | Onde fica | Licença |
|---|---|---|---|---|
| Python | 3.14.6 | linguagem do projeto | instalado no Windows (já existia) | PSF |
| Ollama | 0.40.25 | roda o modelo de IA | `%LOCALAPPDATA%\Programs\Ollama` | MIT |
| Node.js | 24.17.0 | montar a tela web (não é usado depois de montada) | instalado no Windows (já existia) | MIT |
| PostgreSQL (portátil, EDB) | 15.20 | banco de dados | `E:\llm\postgres` | PostgreSQL License |

## Bibliotecas Python (em `E:\llm\.venv`, listadas no `requirements.txt`)
| Biblioteca | Versão | Para quê | Licença |
|---|---|---|---|
| psycopg | 3.3.10 | o Python conversar com o PostgreSQL | LGPL 3.0 |
| psycopg-binary | 3.3.10 | partes compiladas do psycopg | LGPL 3.0 |
| prompt_toolkit | 3.0.53 | a caixa de texto e a barra de situação | BSD |
| wcwidth | 0.9.6 | largura dos caracteres (vem com o prompt_toolkit) | MIT |
| tzdata | 2026.6 | fusos horários (vem junto com o psycopg) | Apache 2.0 |
| sqlglot | 30.41.0 | entender o SQL que a IA escreve, para recusar o que não é leitura e aplicar os filtros (procurar palavras proibidas no texto seria fácil de enganar) | MIT |
| fastapi | 0.168.4 | os endereços da web e a conferência do que chega | MIT |
| uvicorn | 0.58.0 | o programa que escuta a porta e entrega os pedidos ao FastAPI | BSD |

Vêm junto com o FastAPI e o uvicorn, com a versão fixada no `requirements.txt`: annotated-doc,
annotated-types, anyio, click, colorama, h11, idna, opentelemetry-api, pydantic, pydantic_core,
starlette, typing-inspection e typing_extensions.

`.venv` é um "ambiente virtual": uma pasta com as bibliotecas só deste projeto.

Da biblioteca padrão do Python (sem instalar): `json`, `urllib`, `http.client`, `gzip`,
`subprocess`, `secrets`, `re`, `unittest`, entre outras.

## Modelos de IA (em `C:\Users\luizh\.ollama\models`)
| Modelo | Tamanho | Situação | Licença |
|---|---|---|---|
| `qwen3:8b` | 5,2 GB | reserva e comparação | Apache 2.0 |
| `gemma4:12b` | 7,7 a 8,0 GB | em uso | não conferida |

## Dados (em `E:\llm\dados`, não compartilhar)
| Item | O que é |
|---|---|
| `dump_homologacao.sql.gz` | cópia original do banco de homologação |
| `pg/` | os bancos do PostgreSQL: `homologacao` (real), `oraculo` (memória) e `loja` (exemplo) |
| `acesso_do_chat.txt` | tabelas e colunas que o chat **não** pode ler |
| `pg.log`, `restauracao.log` | registros do PostgreSQL |

As senhas geradas ficam em `E:\llm\.env`.

## Tela web (em `E:\Frontend Oraculo`)
| Biblioteca | Versão | Para quê | Licença |
|---|---|---|---|
| vue | 3.5.48 | a tela, dividida em peças | MIT |
| vue-router | 5.7.6 | os endereços `/` e `/admin` | MIT |
| vite | 8.4.5 | monta a tela em `dist/` (só para programar) | MIT |
| @vitejs/plugin-vue | 6.1.2 | ensina o Vite a ler arquivos `.vue` (só para programar) | MIT |

As versões exatas ficam no `package-lock.json`. Nenhuma fonte é baixada (usa a Segoe UI do
Windows) e nada vem de outro site: os efeitos (íris, névoa, estrelas) são código próprio.

## Serviço externo
[Tavily](https://tavily.com): busca na internet do comando `/web` (1.000 buscas grátis por
mês). Usado pela biblioteca padrão, sem instalar nada. Chave em `E:\llm\.env`.

[AwesomeAPI](https://docs.awesomeapi.com.br): cotação ao vivo de dólar, euro, libra e bitcoin,
sem chave.

## Mudanças no Windows
- Ollama instalado; o início automático junto com o Windows foi desativado.
- O PostgreSQL não foi instalado como serviço: só liga quando você manda.
- O `instalar.bat` cria o atalho `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`
  (comando `oraculo`).

## Para remover
1. Rodar `parar.bat` e apagar a pasta `E:\llm` (leva o PostgreSQL, os bancos e as bibliotecas) e a pasta
   `E:\Frontend Oraculo`.
2. Desinstalar o Ollama pelo Windows e conferir se `C:\Users\luizh\.ollama` foi apagada.
3. Apagar o atalho `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`.
