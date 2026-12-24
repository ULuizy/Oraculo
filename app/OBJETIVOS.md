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

Status: feito em 23/12/2026, com uma mudança pedida pelo usuário: em vez do `.env`, **cada empresa põe o próprio token na
página Empresa e escolhe um dos modelos que ele alcança** (GPT, Claude, Gemini, Grok ou DeepSeek). Sem isso, usa a IA local. O token fica cifrado, e a
tela avisa o que passa a sair do servidor. Falta testar com um provedor de verdade.

---

# O que falta para vender às empresas

Lista de 23/12/2026. Marque `[x]` com a data quando concluir. Os 4 objetivos acima continuam valendo;
aqui está o caminho até o primeiro cliente pagante.

## Etapa 1 — Sem isso, não dá para vender

- [x] **IA na nuvem (5 provedores), junto com a local.** É o objetivo 4 (23/12/2026).
- [ ] **Testar a IA na nuvem com um token de verdade** e medir quanto custa uma pergunta.
- [ ] **Provar que ele acerta.** Montar cerca de 50 perguntas com a resposta conhecida e medir com o modelo real.
      Até aqui, só houve medições pequenas num banco real (4 perguntas numa, 3 noutra); o resto foi com modelo de mentira.
- [ ] **Camada semântica por empresa.** É o objetivo 2: KPIs, regras e exemplos de perguntas, que a própria
      empresa consiga editar na tela.
- [ ] **Sair do PC.** Servidor com domínio próprio, HTTPS, cópia de segurança automática e aviso quando cair.
- [ ] **Testar no mundo real:** Conector num servidor de verdade, SQL Server, celular, túnel ou domínio, e várias
      pessoas usando ao mesmo tempo.

## Etapa 2 — Para cobrar com segurança

- [ ] **Contrato, termos de uso e política de privacidade (LGPD)**, com um advogado. Dizer para onde os dados vão.
- [ ] **E-mail:** confirmar o cadastro e recuperar a senha.
- [ ] **Planos, cobrança e limite de uso por empresa.** Na nuvem cada uma já paga a própria IA; falta para a IA local e as buscas.
- [ ] **Segundo fator no login**, começando pelo administrador.
- [ ] **Teste de invasão** feito por outra pessoa.

Já feito: senha cifrada no navegador, com token de uso único, e limite de tentativas (23/12/2026).

## Etapa 3 — Para vender melhor

- [ ] **Conversas salvas:** hoje somem ao sair.
- [ ] **Gráficos e exportar para Excel.**
- [ ] **Demonstração** com dados fictícios e guia de primeiros passos.
- [ ] **Registro de quem consultou o quê:** só se o usuário pedir. A auditoria foi retirada a pedido dele em
      23/12/2026; fica anotado porque empresas maiores costumam exigir.

## Decisão em aberto: onde o sistema roda

O objetivo 1 diz que nada sai da empresa do cliente, mas num servidor nosso os dados passam por nós.

- **Na nuvem:** mais fácil de vender e de manter.
- **Instalado no cliente:** mais privado, mas cada venda exige instalação, suporte e uma máquina boa.

Sugestão do Claude: começar pela nuvem e instalar só para quem exigir. **O usuário ainda não decidiu.**

## Primeiro cliente

Depois da medição de acertos: um piloto com uma ou duas empresas conhecidas, com desconto e um
usuário de banco que só lê. As perguntas reais delas dizem o que fazer em seguida.

---

Regras gerais: nada vaza entre empresas; leitura garantida em profundidade (validador +
sessão só leitura + usuário de banco sem permissão de escrita); não quebrar o uso atual;
branch, commit e push só quando o usuário pedir.
