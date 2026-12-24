# Objetivos do Oráculo (produto)

Data: 23/12/2026. Estes são os 4 objetivos do Oráculo como produto para empresas.
Não apagar este arquivo; atualizar o status de cada objetivo quando ele for concluído.

## 1. Privacidade total — nada sai da empresa do cliente

O modelo roda local (Ollama) dentro da empresa do cliente, por padrão. Nem o schema
(nome das tabelas) sai de lá. Modelo via API só se o cliente escolher — e, nesse caso,
avisar que schema e perguntas vão para o provedor.

Status: feito no modo local. API opcional: ver objetivo 4.

## 2. Camada semântica — acertar "qualquer query"

O modelo precisa entender o negócio de cada cliente: o que cada tabela significa, KPIs,
regras (ex.: "lead apagado não conta"). Sem isso, ele erra a tabela e responde outra coisa.

Status: embrião — existe o `BANCO.md` com explicações por tabela, e desde 23/12/2026 cada
empresa tem o seu. Falta: camada por
cliente (KPIs + regras + exemplos de perguntas).

## 3. Separação por empresas (multi-empresa) — FEITO

Cada empresa é um tenant isolado: a empresa conecta o próprio banco e gerencia os
próprios funcionários.

- **Conta Empresa:** a empresa se cadastra sozinha na tela, sem convite (23/12/2026). Conta criada em `/admin` ou no PC também é de uma empresa. É de dentro dela que
  se criam, removem e gerenciam as subcontas dos funcionários.
- **Superusuário:** cuida do sistema inteiro em `/admin`, com login separado do chat e tela no formato do admin
  do Django (23/12/2026). Só se cria no PC, pelo prompt, por quem tem o código.
- **Núcleo da empresa:** cada empresa tem a sua alma e a sua memória. A empresa e os funcionários
  dela veem esse núcleo, e nunca o de outra. O que ele aprende com cada pessoa é só dela.
- **Subcontas:** cada funcionário tem login próprio e vê só os dados que lhe correspondem.
- **Validador de leitura:** toda consulta gerada passa por um validador que rejeita qualquer
  coisa que não seja leitura, antes de executar.
- **Filtros por funcionário:** criados na ficha de cada um e só dele; filtros (ex.: região, vendedor, filial) aplicados automaticamente
  a toda pergunta; filtros só restringem, nunca ampliam.
- **Auditoria:** existiu e foi retirada em 23/12/2026, a pedido do usuário.

Status: feito em 23/12/2026 (como usar: README, "Empresas e funcionários"). Testado com
modelo de mentira; falta usar com o modelo real.

- **Banco pela tela (23/12/2026):** a empresa conecta o próprio banco na página Empresa e escolhe os
  schemas que a IA lê. PostgreSQL, MySQL/MariaDB e SQL Server; SSL obrigatório com certificado conferido;
  senha cifrada. Para banco fechado há o **Conector**, um programa que roda ao lado do banco e recebe as consultas por
  HTTPS (os mesmos bancos; falta instalar num servidor de verdade e testar o SQL Server). O superusuário não conecta mais.

## 4. Modelo configurável por provedor

O modelo é escolhido em configuração (`.env`): `ollama` (local, padrão), `openai`
(GPT via API) e `anthropic` (Claude via API). Chave só no `.env`; streaming continua
funcionando; testes com mock.

Status: é a **próxima tarefa** (dito pelo usuário em 23/12/2026). Terá as duas opções, local e nuvem. Nada
no código ainda; `app/nucleo/cofre.py` já serve para guardar as chaves.

---

Regras gerais: nada vaza entre empresas; leitura garantida em profundidade (validador +
sessão só leitura + usuário de banco sem permissão de escrita); não quebrar o uso atual;
branch, commit e push só quando o usuário pedir.
