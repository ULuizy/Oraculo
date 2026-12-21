# Tudo o que o projeto usa

## Programas
| Programa | Versão | Para quê | Onde fica | Licença |
|---|---|---|---|---|
| Python | 3.14.6 | linguagem do projeto | instalado no Windows (já existia) | PSF |
| Ollama | 0.40.25 | roda o modelo de IA | `%LOCALAPPDATA%\Programs\Ollama` | MIT |
| PostgreSQL (portátil, EDB) | 15.20 | banco de dados | `E:\llm\postgres` | PostgreSQL License |

## Bibliotecas Python (em `E:\llm\.venv`, listadas no `requirements.txt`)
| Biblioteca | Versão | Para quê | Licença |
|---|---|---|---|
| psycopg | 3.3.10 | o Python conversar com o PostgreSQL | LGPL 3.0 |
| psycopg-binary | 3.3.10 | partes compiladas do psycopg | LGPL 3.0 |
| prompt_toolkit | 3.0.53 | a caixa de texto e a barra de situação | BSD |
| wcwidth | 0.9.6 | largura dos caracteres (vem com o prompt_toolkit) | MIT |
| tzdata | 2026.6 | fusos horários (vem junto com o psycopg) | Apache 2.0 |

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
Sem bibliotecas nem fontes baixadas: usa a fonte do sistema (Segoe UI no Windows) e só
JavaScript puro (`chat.js`, `alma.js`). A antiga fonte VT323 (`fonte.ttf`) não é mais servida.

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
1. Rodar `parar.bat` e apagar a pasta `E:\llm` (leva o PostgreSQL, os bancos e as bibliotecas).
2. Desinstalar o Ollama pelo Windows e conferir se `C:\Users\luizh\.ollama` foi apagada.
3. Apagar o atalho `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`.
