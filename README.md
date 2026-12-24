# Chat com banco de dados

Um assistente que conversa em português sobre qualquer assunto e, quando a pergunta pede
dados da empresa, consulta o banco antes de responder. Roda no próprio computador, no terminal
ou pelo navegador.

O servidor é em **Python com FastAPI** (esta pasta) e a tela é em **Vue 3**
(`E:\Frontend Oraculo`, com README próprio).

```
pergunta → a IA decide o que consultar
             nada     → responde direto
             banco    → escolhe tabelas → escreve o SQL → consulta
             internet → monta a busca → lê as páginas
           com o resultado, ela decide se falta algo → resposta
```

## Sumário

- [Como usar](#como-usar)
- [Chat pela web](#chat-pela-web)
- [Pesquisar na internet](#pesquisar-na-internet)
- [Instalar em outro PC (Windows)](#instalar-em-outro-pc-windows)
- [Testes](#testes)
- [Pastas](#pastas)
- [Contas e administrador](#contas-e-administrador)
- [Empresas e funcionários](#empresas-e-funcionários)
- [O que o chat pode ler](#o-que-o-chat-pode-ler)
- [Modelos](#modelos)
- [Limitações](#limitações)
- [Como ele entende o banco](#como-ele-entende-o-banco)
- [Alma e memória](#alma-e-memória)

## Como usar

- **Iniciar:** dois cliques em `iniciar.bat` (liga o PostgreSQL e o Ollama e abre o chat),
  ou digite `oraculo` no terminal, em qualquer pasta.
  O comando é o arquivo `%LOCALAPPDATA%\Microsoft\WindowsApps\oraculo.cmd`, criado pelo
  `instalar.bat`. Se a pasta do projeto mudar de lugar, rode o `instalar.bat` de novo.
- **Copiar e colar:** marque o texto arrastando o mouse (na caixa, também com Shift+setas) e
  aperte `Ctrl+C`; `Ctrl+V` cola na caixa. Sem nada marcado, `Ctrl+C` interrompe a resposta.
- **Sair do chat:** digite `sair`.
- **Desligar:** dois cliques em `parar.bat`.

No alto fica o logo do ORÁCULO; embaixo, a caixa de texto com o modelo em uso e se ele
está iniciando, pronto ou fora da memória. A tela mostra o SQL usado, a resposta e o que
mudou na memória. Se aparecer *"Respondendo sem consultar o banco"*, a resposta **não** vem
dos seus dados. Para ver cada passo da IA, mude `MOSTRAR_PASSOS` para `True` em
`app/config.py`.

## Chat pela web

O servidor roda neste PC e entrega a tela, que fica em `E:\Frontend Oraculo`. Na primeira vez, e
sempre que mudar algo na tela, monte-a (precisa do [Node.js](https://nodejs.org)):

```
cd "E:\Frontend Oraculo"
npm install
npm run build
```

1. A empresa se cadastra sozinha: na tela de entrada, **Cadastrar minha empresa** (nome, e-mail e senha, sem convite;
   até 10 empresas novas por hora). **O link é público: quem o tiver pode criar conta e usar a IA deste PC**, mas nunca vê dados
   de outra empresa. O e-mail não é confirmado. Você também pode dar acesso por `/admin` (**Contas** ou **Convites**) ou por aqui:
   - `usuarios.bat convite "Nome da Empresa"`: a pessoa clica em **Tenho um convite** na tela e escolhe
     e-mail e senha (10 caracteres ou mais). Cada convite serve para uma conta e vale 7 dias.
   - `usuarios.bat criar ana@empresa.com "Nome da Empresa"`: você cria; a senha aparece **uma vez**.

   Essas contas são sempre **de uma empresa**. As dos funcionários, a própria empresa cria, dentro da
   conta dela (veja [Empresas e funcionários](#empresas-e-funcionários)).

   O login é o **e-mail**. Cada um troca a própria senha em **Trocar senha**, no menu da conta (o nome de exibição, com
   `/usuario eu nome ...`). Esqueceu a senha? Rode
   `usuarios.bat criar EMAIL` para gerar outra. `usuarios.bat listar` mostra quem existe e
   `usuarios.bat remover EMAIL` tira o acesso na hora. Depois de 5 senhas erradas seguidas, o
   nome fica 5 minutos bloqueado.
   Contas antigas com nome simples continuam entrando; para passá-las ao e-mail, com a
   memória e os papéis: `usuarios.bat unir NOMEANTIGO EMAIL`.
2. Rode `web.bat` e deixe a janela aberta. Teste em <http://localhost:8050>.
3. Para abrir de fora, encaminhe a porta 8050 no túnel. No VS Code: aba **Portas** >
   **Encaminhar uma porta** > `8050`; depois clique com o botão direito > **Visibilidade da
   porta** > **Pública**. Envie o endereço `https://...` gerado.

A senha sai do navegador já cifrada, num token que serve uma vez só: nem o túnel nem a aba Rede do navegador a mostram.
Por isso, de fora, só funciona pelo endereço `https`.

O servidor só atende o próprio PC: de fora, o caminho é o túnel. Cada usuário tem a própria
memória. Uma pergunta é respondida por vez; as outras esperam na fila.

> **Quem tem "tudo da empresa" vê todos os dados liberados do banco**, inclusive nomes,
> e-mails, telefones e mensagens. Para os outros, use os filtros. Use sempre o
> endereço `https` do túnel e feche o `web.bat` quando não estiver usando.

## Pesquisar na internet

A própria IA decide se consulta o banco, a internet, os dois ou nenhum. Funciona com qualquer
modelo do Ollama; os que têm a marca *tools* usam o jeito nativo deles. Quanto melhor o modelo,
melhor a decisão.

Pergunte normalmente: quando o assunto é atual (notícias, preços, clima) ou você pede para
pesquisar, o Oráculo busca sozinho, avisa o que buscou e mostra as páginas usadas. Para forçar
a busca, comece com `/web`. Dólar, euro, libra e bitcoin vêm de um serviço de cotação ao
vivo, com o horário.

Precisa de uma chave grátis do [Tavily](https://tavily.com) (1.000 buscas por mês, sem cartão)
numa linha do arquivo `.env`: `TAVILY_API_KEY=sua_chave`.

> A busca é enviada ao Tavily, que pode guardar e usar o texto. Ela é montada só com o que
> você digitou, nunca com dados do banco. Como a decisão é do modelo, ele pode errar: não
> escreva dados de clientes em conversa solta. Sem chave no `.env`, não há busca.

## Instalar em outro PC (Windows)

Faça à mão, uma vez:
1. Instale o [Python](https://www.python.org/downloads/) (marque *Add python.exe to PATH*) e o
   [Ollama](https://ollama.com/download). Para o chat pela web, também o
   [Node.js](https://nodejs.org).
2. Copie a pasta do projeto e, ao lado dela, a pasta `Frontend Oraculo`.
3. Extraia o PostgreSQL 15 portátil (zip da EDB) em `postgres\pgsql`.

Depois dê dois cliques em `instalar.bat`. Ele monta a `.venv`, instala as bibliotecas, baixa o
modelo, cria o banco do próprio Oráculo, monta a tela web e cria o comando `oraculo`. Se faltar algo, ele
diz o quê; pode rodar quantas vezes precisar.

Versões e licenças: [FERRAMENTAS.md](FERRAMENTAS.md).

## Testes

| Comando (em `E:\llm`) | O que faz | Precisa de |
|---|---|---|
| `.venv\Scripts\python -m unittest` | testa o código, as travas do banco e tenta vazar dados entre empresas, num PostgreSQL temporário, com SSL, que é apagado no fim | a pasta `postgres/` |
| `npm test`, em `E:\Frontend Oraculo` | testa o texto formatado da tela | Node.js |
| `.venv\Scripts\python -m testes.avaliar_modelo` | 33 perguntas, com uma lojinha criada na hora | Ollama |
| `.venv\Scripts\python -m testes.avaliar_modelo gemma4:12b` | o mesmo com outro modelo | idem |

## Pastas

| Pasta | Conteúdo |
|---|---|
| `app/config.py` | as configurações |
| `conector/` | o Conector: o programa que a empresa instala ao lado do banco dela |
| `app/nucleo/` | o que o Oráculo sabe fazer, igual no terminal e na web: `chat.py` (fluxo), `modelo.py` (IA), `banco.py`, `conectores/` (um arquivo por tipo de banco), `conexoes.py`, `cofre.py`, `internet.py`, `memoria.py`, contas e permissões, `empresas.py`, `validador.py`, `filtros.py` |
| `app/terminal/` | o chat no terminal |
| `app/api/` | o servidor web (FastAPI): `rotas/` (os endereços), `sessoes.py` (quem entrou), `esquemas.py` (o que cada pedido precisa ter), `transmissao.py` (a resposta chegando aos poucos), `protecao.py` |
| `scripts/` | instalar, preparar o banco do Oráculo e cuidar de contas e empresas |
| `testes/` | testes do código, das travas e avaliação do modelo |
| `dados/` | o banco do Oráculo, cópias e certificados (dados sensíveis) |
| `postgres/`, `.venv/` | PostgreSQL e bibliotecas do projeto |

## Contas e administrador

O que vale aqui é só para o banco do próprio Oráculo (contas, memória e permissões). **Os dados
da empresa o Oráculo só lê: nunca altera.**

**O administrador tem um login só dele.** Ele entra em `/admin` (ex.: <http://localhost:8050/admin>), com o e-mail
e a senha de administrador. Esse e-mail **não entra no chat**: lá aparece "Usuário ou senha incorretos",
como se não existisse. E conta do chat não entra em `/admin`. Para conversar, use uma conta Empresa.
A sessão de `/admin` acaba depois de 2 horas sem uso, ou 12 horas ao todo.

**A tela de administração** segue o formato do admin do Django: menu à esquerda, busca, filtros à direita, colunas que
ordenam, páginas, ações em várias linhas de uma vez e tema claro ou escuro (◐, no topo).

| Seção | O que dá para fazer |
|---|---|
| Contas | criar (sempre conta Empresa), mudar nome, e-mail e senha, dar ou tirar o papel Empresa, desativar, reativar e apagar |
| Empresas | cadastrar, renomear, desativar, apagar (com tudo o que é dela) e editar o núcleo da IA (alma e anotações) de cada uma |
| Convites | criar, apagar e ver se já foi usado ou venceu (o código só aparece ao criar) |
| Memórias | ver, incluir, trocar, esquecer e apagar o que o Oráculo aprendeu com cada conta |
| Filtros e bancos | ver e apagar; quem cria e muda é a empresa. Endereço e senha do banco não aparecem |
| Administradores | ver, mudar a senha dos outros e apagar (nunca a própria conta); criar é neste PC, com o código (abaixo) |

**Regras**
- **Apagar:** o administrador apaga qualquer registro, um ou vários de uma vez: a tela diz o que some junto e pede para escrever
  "apagar". A empresa apaga só as contas dos funcionários dela, digitando o e-mail. **Não tem volta.** Para só tirar o acesso,
  desative: nada se perde. Apagar uma empresa ou um banco conectado nunca toca no banco de dados da empresa em si.
- **Senha:** o administrador muda a de qualquer um, escolhendo ou sorteando. Pode valer de vez ou só até a pessoa criar a dela.
- Cada pessoa muda a **própria** conta: nome de exibição, e-mail e senha.
- A conta **Empresa** cuida só dos funcionários dela (veja a seção seguinte).
- Pela tela ou pelo chat ninguém vira administrador.

**Como mudar, no terminal e na web** (o comando não passa pelo modelo)

```
/usuario eu nome Luiz H.                    seu nome de exibição
/usuario eu email novo@exemplo.com          seu e-mail (a memória e as permissões vão junto)
/usuario ana@exemplo.com nome Ana Souza     só a conta Empresa, para os funcionários dela
/usuario ana@exemplo.com email ana2@exemplo.com
/usuario ana@exemplo.com senha              gera uma senha nova e mostra uma vez
```

A sua própria senha você troca no menu da conta, na tela web, que pede a senha atual. Depois de
mudar o e-mail, entre de novo com o novo.

**Pelo PC** (`usuarios.bat`)

```
usuarios.bat codigo                cria o código do superusuário, ou troca (pede o atual)
usuarios.bat superusuario EMAIL    cria um administrador, ou gera outra senha para ele (pede o código)
usuarios.bat tirar-superusuario EMAIL    (pede o código)
usuarios.bat permitir empresa EMAIL    a conta passa a gerir a empresa em que está
usuarios.bat liberar EMAIL     (a pessoa vê todos os dados da empresa dela)
usuarios.bat vincular EMAIL    (o terminal deste PC passa a ser essa conta)
usuarios.bat listar
```

**O código do superusuário** (o administrador). Rode `usuarios.bat codigo` uma vez e guarde o código fora
deste PC: ele aparece só ali, e o banco guarda apenas o hash. Enquanto você digita o código, ele não aparece na
tela. É com ele que se cria outro administrador e que se recupera a senha de um que a esqueceu.

> O código impede que alguém crie um superusuário **pelos comandos**. Quem tiver acesso aos arquivos
> deste PC lê a senha do PostgreSQL no `.env` e consegue mexer direto no banco: proteja o PC também.
> Se você perder o código, só dá para trocá-lo assim, direto no banco.

A conta do terminal e a do chat na web são a mesma (a do e-mail), então a memória e a permissão são as
mesmas nos dois. A permissão fica no banco `oraculo`, vale com qualquer modelo e aparece em
`/memoria`. O chat não consegue dar permissão a ninguém, só ler. Colunas de senha, token e chave
da empresa continuam escondidas.

## Empresas e funcionários

Toda conta criada na tela de entrada, no `/admin` ou pelo `usuarios.bat` é uma conta **Empresa** (menos a do convite que a própria empresa manda, que é de funcionário). É de dentro dela que
se criam as contas dos funcionários.

Cada empresa tem o próprio banco, as próprias contas e o próprio núcleo (alma e
memória). Quem é de uma não vê nada da outra.

| Quem | O que faz |
|---|---|
| **Administrador do Oráculo** (você) | cuida de todas as contas e empresas em `/admin`, com login à parte; não conversa com o Oráculo por esse login, não conecta banco e não vê o endereço nem os dados do banco de ninguém |
| **Empresa** | conecta o próprio banco de dados, cria as contas dos funcionários, muda nome, e-mail e senha, desativa, reativa e **apaga** as subcontas, define o que cada uma vê, e pode dar o papel Empresa a outra pessoa dela |
| **Funcionário** | pergunta e vê só o que a empresa liberou |

As contas que já existiam entraram na primeira empresa ("Minha empresa") e veem o mesmo de antes.

**Página Empresa** (ícone de pessoas na barra da esquerda, só para contas Empresa):
- **Pessoas:** digite o e-mail do funcionário e clique em **Criar conta**: aparece uma senha que só serve
  para o primeiro acesso, quando ele cria a dele. Ou use **Convidar por código**. Depois, clicando numa pessoa, escolher "todos os dados da empresa" ou "só a
  parte que os filtros deixarem". Sem uma das duas, ela não vê dado nenhum.
- **Filtros, por funcionário:** ficam na ficha de cada um e valem só para ele. Em **Novo filtro**, dê um
  nome (`vendedor`), escolha a coluna que separa os dados (`vendedor_id`) e escreva o que ele pode ver
  (`12`). Se a mesma informação tem outro nome em outra tabela, use **Outra tabela** (em `vendedores`,
  a coluna é `id`). **Ver o alcance** mostra, antes de salvar, quais tabelas ficam em parte, inteiras
  ou bloqueadas.

**Conectar o banco de dados** (página Empresa, **Banco de dados**). Há dois jeitos:

| | Conexão direta | Conector |
|---|---|---|
| Para quando | o banco aceita conexão de fora (Supabase, AWS, Azure) | o banco é fechado, dentro de um servidor |
| Bancos | PostgreSQL, MySQL/MariaDB e SQL Server | os mesmos |
| O que preencher | servidor, usuário, senha | o endereço do Conector e uma chave |
| Precisa instalar | nada | um programa pequeno ao lado do banco |
| Senha do banco | cifrada no Oráculo | não sai do servidor da empresa |

**Pelo Conector:** na tela, escolha **Conector**, baixe o pacote e crie a chave. Quem cuida do servidor segue o `LEIA-ME.md` do
pacote (é o mesmo de [`conector/LEIA-ME.md`](conector/LEIA-ME.md)): precisa de Docker e de um site com HTTPS. Depois, cole o endereço na
tela, teste e conecte. Não abre a porta do banco nem depende do IP do Oráculo. As linhas de cada resposta
chegam ao Oráculo, como na conexão direta.

**Conexão direta:**
1. Cole o endereço de conexão que o provedor mostra, ou preencha os campos. Serve PostgreSQL (também
   Supabase, Neon, AWS e Azure), MySQL ou MariaDB e SQL Server.
2. **Testar conexão.** O usuário do banco precisa só ler; um que escreva é recusado, e a tela mostra o
   comando para criar um de leitura.
3. Escolha os **schemas** (as "pastas" de tabelas) que a IA pode ler e clique em **Conectar**.

- **SSL é obrigatório**, e o certificado do banco é conferido. Se o provedor usa certificado próprio (AWS,
  Supabase), baixe o arquivo dele e envie na mesma tela.
- **Libere só o IP do Oráculo** no firewall do provedor; a tela mostra qual é. Quem bloqueia é o provedor. Em
  casa esse IP pode mudar; num servidor com IP fixo, escreva `IP_DO_ORACULO=...` no `.env`.
- A senha fica cifrada, não volta para a tela nem vai para a IA. A chave é a `CHAVE_DO_COFRE` do `.env`: sem
  ela, as empresas precisam conectar de novo. **Quem controla o servidor tem a chave e conseguiria decifrar.**
- Trocar por **outro** banco tira o acesso dos funcionários até você dizer de novo o que cada um vê: os
  filtros antigos falavam de outras tabelas. Mudar só os schemas ou a senha mantém tudo.
- **Sem banco conectado**, todos conversam normalmente com a IA.
- Endereço interno (deste PC ou da rede local) é recusado. Se o Oráculo roda dentro da empresa, ponha
  `PERMITIR_REDE_LOCAL=sim` no `.env`; o próprio servidor continua proibido.

**Como os dados ficam protegidos.** O SQL que a IA escreve passa por várias travas:
1. o **validador** entende o SQL e só aceita uma leitura, em tabelas e com funções permitidas;
2. o **programa**, e não a IA, troca cada tabela pelo pedaço que a pessoa pode ver;
3. a sessão do banco é somente leitura (menos no SQL Server, que não tem isso);
4. o usuário do banco não tem permissão de escrita.

Um filtro só restringe. Com dois, valem os dois. Tabela que ele não sabe restringir fica
bloqueada. Quem tem filtro recebe um aviso de que está vendo só uma parte.

**Senha esquecida:** a empresa abre a ficha da pessoa e clica em **Gerar senha nova**. Essa senha só
serve para entrar: a pessoa precisa criar a dela antes de usar o chat, e a tela diz quem gerou e
quando.

> Uma empresa mal-intencionada ainda poderia entrar com a senha gerada, criar outra e ler a memória
> do funcionário. Isso não passa escondido: a senha antiga para de funcionar.

**Apagar uma subconta** tira a conta e a memória dela para sempre; é preciso digitar o e-mail. Para só tirar o acesso, use **Desativar**. Quem
também tem o papel Empresa precisa perdê-lo antes de ser apagado ou de ter a senha gerada.

**A empresa não vê a memória de ninguém na tela**, e as perguntas de cada um não ficam registradas.

**Cadastrar uma empresa** (só neste PC)

```
empresas.bat listar
empresas.bat renomear 1 "Nome da minha empresa"
usuarios.bat convite Acme          (cria a conta Empresa da Acme)
```

Um nome novo no convite já cadastra a empresa. O banco de dados, só ela conecta.

A alma, a memória e as dicas sobre o banco das outras empresas ficam em `oraculo/empresas/NÚMERO/`
(`ALMA.md`, `MEMORIA.md` e `BANCO.md`).

**O que ainda falta**
- O Conector foi testado neste PC, com HTTPS, no PostgreSQL, no MySQL 8.4 e no MariaDB 11.4. Falta instalar num servidor de verdade, com Docker e Nginx.
- O SQL Server ainda não foi testado num banco de verdade; o PostgreSQL, o MySQL e o MariaDB, sim.
- O administrador pode gerar uma senha para uma conta e entrar com ela. Não é escondido: a senha antiga para de
  valer, e a pessoa é avisada de quem gerou a nova.
- Não há registro de quem perguntou o quê nem do que a empresa mudou (a auditoria foi retirada).

## O que o chat pode ler

As tabelas dos schemas que a empresa escolheu, se o usuário do banco também puder lê-las. Para esconder
uma tabela, não dê a esse usuário permissão nela.

Em qualquer tabela o programa esconde as colunas de senha, token, chave de API, credencial, CPF, RG e os
campos JSON.

> **Atenção antes de abrir para outras pessoas:** nomes, e-mails, telefones e mensagens
> continuam visíveis para quem tem acesso a tudo da empresa. Para separar por pessoa, use os
> filtros da página [Empresa](#empresas-e-funcionários).

## Modelos

Consultado no [Ollama](https://ollama.com/library) em 21/12/2026. No banco real, os dois
primeiros da tabela foram comparados em 3 perguntas simples: tempos parecidos (8 a 11 s),
e só o `qwen3:8b` deixou os leads apagados fora da contagem.

| Modelo | Download | Bom para (segundo o fabricante) | Limitações |
|---|---|---|---|
| `qwen3:8b` | 5,2 GB | uso geral, mais de 100 línguas | mais antigo; só texto |
| `nemotron-3.5-bolt:e4b` | 7,9 GB | código, raciocínio, ferramentas | removido: contou leads apagados e conversava pior |
| `qwen3.5:9b` | 6,6 a 7,6 GB | uso geral, 201 línguas | não testado |
| `gemma4:12b` (em uso) | 7,7 a 8,0 GB | raciocínio e código | ainda não avaliado aqui |
| `mimo-v2.6` | 6,6 a 8,7 GB | código e agentes | não testado |
| `gpt-oss:20b` | 14 GB | raciocínio e ferramentas | não cabe inteiro em 12 GB |

Trocar de modelo: `ollama pull nome`, mudar `MODELO` em `app/nucleo/modelo.py`
e rodar a avaliação.

### IA na nuvem

Cada empresa pode usar a própria IA da nuvem, sem depender da placa deste PC:

1. Crie um token na página do provedor, de preferência só para o Oráculo e com limite de gasto.

   | Provedor | Onde criar o token | Saiba antes |
   |---|---|---|
   | GPT (OpenAI) | [platform.openai.com](https://platform.openai.com/api-keys) | |
   | Claude (Anthropic) | [platform.claude.com](https://platform.claude.com/keys/api-keys) | em "Scope", escolha um workspace; o login do Claude Code não serve |
   | Gemini (Google) | [aistudio.google.com](https://aistudio.google.com/apikey) | no uso gratuito, o Google aproveita o conteúdo para melhorar os produtos dele |
   | Grok (xAI) | [console.x.ai](https://console.x.ai/team/default/api-keys) | |
   | DeepSeek | [platform.deepseek.com](https://platform.deepseek.com/api_keys) | a política dela diz que guarda dados na China |

2. Na página **Empresa > Inteligência artificial**, escolha o provedor, cole o token e clique em
   **Ver modelos disponíveis**.
3. Escolha o modelo, confirme o aviso e clique em **Usar este modelo**. Ele é testado antes de valer.

O modelo que está respondendo, na nuvem ou local, aparece no topo do chat, e o Oráculo sabe dizer qual é se você perguntar.

O provedor cobra direto da empresa, pelo uso. As perguntas, os nomes das tabelas, os dados consultados e a memória
de quem pergunta passam a ir para ele. **Voltar para a IA local** apaga o token na hora. Ainda não foi testado com um
token de verdade. Preços: [OpenAI](https://developers.openai.com/api/docs/pricing) e
[Anthropic](https://platform.claude.com/docs/en/models/overview).

## Limitações

- O chat abre em uma tela separada: role com a roda do mouse ou PageUp/PageDown. Não há
  barra de rolagem, e arrastar o mouse até a borda não rola a tela sozinho.
- O modelo local é pequeno: não se compara ao GPT, pode inventar respostas e só usa a internet para
  pesquisar (com a chave do Tavily).
- Pode escolher a tabela errada ou escrever uma consulta que roda e responde outra coisa.
- A conversa fica guardada só enquanto o chat está aberto. Em conversas longas o começo
  deixa de caber no modelo (ele avisa) e as respostas ficam mais lentas.
- Faz no máximo 5 consultas por pergunta. Consultas complexas podem sair erradas: confira o
  SQL mostrado na tela.
- Mostra no máximo 50 linhas por consulta; consultas acima de 15 segundos são canceladas.
- Tabela criada há menos de 10 minutos pode ainda não aparecer para a IA.

## Como ele entende o banco

Antes de escrever o SQL, o modelo recebe as colunas, as ligações entre as tabelas e os
índices. Quem decide usar um índice é o banco; o modelo é orientado a escrever a
consulta de um jeito que permita isso. Quando ele confundir uma tabela, escreva uma linha
começando com `- ` em `oraculo/BANCO.md`, explicando para que ela serve.

## Alma e memória
O jeito de conversar é inspirado no Muse, da Meta: caloroso, direto, um pouco brincalhão e
com opinião. Na primeira conversa ele se apresenta e pergunta seu nome. Diferente do Muse, ele
só lê o banco: não age em outros apps e não manda avisos.

- `oraculo/ALMA.md`: quem o Oráculo é e como fala. Edite à vontade; vale na próxima pergunta.
  É a alma da primeira empresa; as outras começam com a de `oraculo/ALMA_PADRAO.md` até ganharem a
  própria. O administrador também edita a de cada empresa em `/admin`, seção **Empresas**.
- **Painel Alma e Memória (na tela web):** os botões **Alma** e **Memória** na barra da esquerda (ou `/alma`
  e `/memoria` na caixa) abrem o painel **Núcleo** ao lado: a aba Alma mostra o `ALMA.md`
  dividido pelos títulos; a aba Memória, o que o Oráculo aprendeu e as anotações (`MEMORIA.md`).
  **Regra do sistema:** cada empresa tem o seu núcleo, e a conta Empresa e todos os funcionários dela veem a
  mesma alma e a mesma memória da empresa (as anotações); nunca as de outra. Já o que ele aprende
  conversando é de cada pessoa: nem os colegas nem a empresa veem. Aqui é só leitura: **quem
  altera é o administrador**, em `/admin`. Nada é apagado: ao salvar, a versão anterior fica em
  `oraculo/versoes_antigas/`. Cuidado: as anotações aparecem para toda a empresa.
- **O que ele aprende** fica no banco `oraculo`, separado dos dados da empresa, com data e por
  conta (e-mail). Pode dizer "lembre que..." ou "esqueça...". Esquecer não apaga: o item
  vai para o histórico. Esse banco fica em `dados/`: faça backup da pasta para não perdê-lo.
- No chat do terminal, `/alma` mostra a personalidade; `/memoria`, as anotações, o aprendido e o
  histórico. Na web, digitar `/` abre a lista de comandos; `/quieto` esconde etapas, tempos e SQL
  (fica guardado no navegador).
- Depois de cada resposta há um passo a mais (o modelo decide o que guardar), então a próxima
  pergunta espera um pouco. Um modelo pequeno pode guardar coisa errada: confira de vez em quando.
