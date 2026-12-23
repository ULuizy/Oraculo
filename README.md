# Chat com banco de dados

Um assistente que conversa em português sobre qualquer assunto e, quando a pergunta pede
dados da empresa, consulta o banco antes de responder. Roda no próprio computador, no terminal
ou pelo navegador.

O servidor é em **Python com FastAPI** (esta pasta) e a tela é em **Vue 3**
(`E:\Frontend Oraculo`, com README próprio).

```
pergunta → precisa do banco?
             não → o modelo responde direto
             sim → escolhe tabelas → escreve o SQL → banco → resposta
```

## Sumário

- [Como usar](#como-usar)
- [Chat pela web](#chat-pela-web)
- [Pesquisar na internet](#pesquisar-na-internet)
- [Instalar em outro PC (Windows)](#instalar-em-outro-pc-windows)
- [Testes](#testes)
- [Pastas](#pastas)
- [Contas e administrador](#contas-e-administrador)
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

1. Dê acesso a alguém de um destes jeitos:
   - `usuarios.bat convite`: a pessoa clica em **Criar conta** na tela e escolhe e-mail e senha
     (10 caracteres ou mais). Cada convite serve para uma pessoa e vale 7 dias.
   - `usuarios.bat criar ana@empresa.com`: você cria; a senha aparece **uma vez**.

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

O servidor só atende o próprio PC: de fora, o caminho é o túnel. Cada usuário tem a própria
memória. Uma pergunta é respondida por vez; as outras esperam na fila.

> **Quem tiver usuário e senha vê todos os dados liberados do banco**, inclusive nomes,
> e-mails, telefones e mensagens. Crie acesso só para quem pode ver tudo isso, use sempre o
> endereço `https` do túnel e feche o `web.bat` quando não estiver usando.

## Pesquisar na internet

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
4. Copie o dump para `dados\dump_homologacao.sql.gz` (tem dados da empresa: transfira com
   cuidado).

Depois dê dois cliques em `instalar.bat`. Ele monta a `.venv`, instala as bibliotecas, baixa o
modelo, restaura o banco, aplica as permissões, monta a tela web e cria o comando `oraculo`. Se faltar algo, ele
diz o quê; pode rodar quantas vezes precisar.

Só para avaliar modelos, crie também o banco de exemplo:
`.venv\Scripts\python -m scripts.criar_banco`.

Versões e licenças: [FERRAMENTAS.md](FERRAMENTAS.md).

## Testes

| Comando (em `E:\llm`) | O que faz | Precisa de |
|---|---|---|
| `.venv\Scripts\python -m unittest` | testa o código e as travas do banco (cria e remove o banco `oraculo_teste`) | PostgreSQL, só para as travas |
| `npm test`, em `E:\Frontend Oraculo` | testa o texto formatado da tela | Node.js |
| `.venv\Scripts\python -m testes.avaliar_modelo` | 14 perguntas sobre o banco `loja` | Ollama e PostgreSQL |
| `.venv\Scripts\python -m testes.avaliar_modelo gemma4:12b` | o mesmo com outro modelo | idem |

## Pastas

| Pasta | Conteúdo |
|---|---|
| `app/config.py` | as configurações |
| `app/nucleo/` | o que o Oráculo sabe fazer, igual no terminal e na web: `chat.py` (fluxo), `modelo.py` (IA), `banco.py`, `internet.py`, `memoria.py`, contas e permissões |
| `app/terminal/` | o chat no terminal |
| `app/api/` | o servidor web (FastAPI): `rotas/` (os endereços), `sessoes.py` (quem entrou), `esquemas.py` (o que cada pedido precisa ter), `transmissao.py` (a resposta chegando aos poucos), `protecao.py` |
| `scripts/` | instalar e preparar os bancos (real, memória e exemplo) |
| `testes/` | testes do código, das travas e avaliação do modelo |
| `dados/` | dump, bancos e relatório de acesso (dados sensíveis) |
| `postgres/`, `.venv/` | PostgreSQL e bibliotecas do projeto |

## Contas e administrador

O que vale aqui é só para o banco do próprio Oráculo (contas, memória e permissões). **Os dados
da empresa o Oráculo só lê: nunca altera.**

**Regras**
- **Apagar: só uma conta inteira, só o administrador e só pela tela de administração.** Não tem
  volta. Tirar o acesso (`usuarios.bat remover`) só marca a conta como desativada, sem apagar nada.
- Cada pessoa muda a **própria** conta: nome de exibição, e-mail e senha.
- O **administrador** muda a conta de **qualquer** pessoa: nome, e-mail e senha (a senha nova é
  gerada e mostrada uma vez).
- Quem é administrador só se define no seu PC (`usuarios.bat permitir`); nem o administrador
  promove alguém pelo chat.

**Como mudar, no terminal e na web** (o comando não passa pelo modelo)

```
/usuario eu nome Luiz H.                    seu nome de exibição
/usuario eu email novo@exemplo.com          seu e-mail (a memória e as permissões vão junto)
/usuario ana@exemplo.com nome Ana Souza     só administrador
/usuario ana@exemplo.com email ana2@exemplo.com
/usuario ana@exemplo.com senha              só administrador: gera uma senha nova e mostra uma vez
```

A sua própria senha você troca no menu da conta, na tela web, que pede a senha atual. Depois de
mudar o e-mail, entre de novo com o novo.

**Pelo PC** (`usuarios.bat`)

```
usuarios.bat permitir administrador EMAIL
usuarios.bat revogar administrador EMAIL
usuarios.bat vincular EMAIL    (o terminal deste PC passa a ser essa conta)
usuarios.bat listar
```

A conta do terminal e a da web são a mesma (a do e-mail), então a memória e a permissão são as
mesmas nos dois. A permissão fica no banco `oraculo`, vale com qualquer modelo e aparece em
`/memoria`. O chat não consegue dar permissão a ninguém, só ler. Colunas de senha, token e chave
da empresa continuam escondidas.

## O que o chat pode ler

**Todas as tabelas** do esquema `public`, menos as que você escrever em
`tabelas_bloqueadas.txt` (uma por linha). Depois de mudar o arquivo, ou de trocar de banco ou
criar tabelas, rode `.venv\Scripts\python -m scripts.preparar_banco`.

Em qualquer tabela ficam escondidas as colunas de senha, token, chave de API, credencial, CPF,
RG e os campos JSON. Quem bloqueia é o PostgreSQL; o que ficou de fora aparece em
`dados/acesso_do_chat.txt`.

> **Atenção antes de abrir para outras pessoas:** nomes, e-mails, telefones e mensagens
> continuam visíveis, e o chat **não separa os dados por cliente ou usuário**. Quem usar
> o chat pode ver registros de todos.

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

Trocar de modelo: `ollama pull nome`, mudar `MODELO` em `app/modelo.py`
e rodar a avaliação.

Alternativa paga por API, sem depender da placa: Claude Haiku 5.5 (a partir de US$ 0,10 /
US$ 0,50 por milhão de tokens), Sonnet 5.5 (US$ 2 / 10) e Opus 5.5 (US$ 4 / 20), conforme a
[página de modelos](https://platform.claude.com/docs/en/models/overview). Os dados enviados
saem do seu computador e o código precisa ser adaptado.

## Limitações

- O chat abre em uma tela separada: role com a roda do mouse ou PageUp/PageDown. Não há
  barra de rolagem, e arrastar o mouse até a borda não rola a tela sozinho.
- É um modelo pequeno: não se compara ao GPT, pode inventar respostas e só usa a internet para
  pesquisar (com a chave do Tavily).
- Pode escolher a tabela errada ou escrever uma consulta que roda e responde outra coisa.
- A conversa fica guardada só enquanto o chat está aberto. Em conversas longas o começo
  deixa de caber no modelo (ele avisa) e as respostas ficam mais lentas.
- Faz no máximo 5 consultas por pergunta. Consultas complexas podem sair erradas: confira o
  SQL mostrado na tela.
- Mostra no máximo 50 linhas por consulta; consultas acima de 15 segundos são canceladas.
- Os dados são a cópia do dump: não se atualizam sozinhos.

## Como ele entende o banco

Antes de escrever o SQL, o modelo recebe as colunas, as ligações entre as tabelas e os
índices. Quem decide usar um índice é o PostgreSQL; o modelo é orientado a escrever a
consulta de um jeito que permita isso. Quando ele confundir uma tabela, escreva uma linha
começando com `- ` em `oraculo/BANCO.md`, explicando para que ela serve.

## Alma e memória
O jeito de conversar é inspirado no Muse, da Meta: caloroso, direto, um pouco brincalhão e
com opinião. Na primeira conversa ele se apresenta e pergunta seu nome. Diferente do Muse, ele
só lê o banco: não age em outros apps e não manda avisos.

- `oraculo/ALMA.md`: quem o Oráculo é e como fala. Edite à vontade; vale na próxima pergunta.
  Vale para todas as pessoas. O administrador também pode editá-la pela página **Alma** da
  tela (veja abaixo).
- **Tela de administração (na web, só para o administrador):** o escudo na barra da esquerda
  (ou o endereço `/admin`) abre a lista de todas as contas, com busca e filtros. Clicando numa
  conta você vê e muda o nome de exibição, o e-mail e a senha (gerada e mostrada uma vez), os
  papéis e a memória dela, inclusive o que foi esquecido. Também mostra os convites (sem o código).
  No fim da ficha dá para **apagar a conta para sempre** (com a memória e os papéis): é preciso
  digitar o e-mail dela. Não apaga a própria conta nem quem tem papel; não tem volta.
  Desativar conta, criar convite e dar papel continuam só no PC, pelo `usuarios.bat`.
- **Painel Alma e Memória (na tela web):** os botões **Alma** e **Memória** na barra da esquerda (ou `/alma`
  e `/memoria` na caixa) abrem o painel **Núcleo** ao lado: a aba Alma mostra o `ALMA.md`
  dividido pelos títulos; a aba Memória, o que o Oráculo aprendeu e as anotações (`MEMORIA.md`).
  O administrador muda um item clicando nele e confirmando com o ✓ (ou Enter).
  A alma e as anotações são as que já existem no projeto e valem para **todas** as pessoas. Qualquer pessoa vê, mas **só o
  administrador altera**: salva a alma e as anotações, escolhe uma pessoa na lista e inclui,
  troca ou esquece os fatos e jeitos dela. Nada é apagado: ao salvar, a versão anterior fica em
  `oraculo/versoes_antigas/`. Cuidado: as anotações aparecem para todos.
- **O que ele aprende** fica no banco `oraculo`, separado dos dados da empresa, com data e por
  conta (e-mail). Pode dizer "lembre que..." ou "esqueça...". Esquecer não apaga: o item
  vai para o histórico. Esse banco fica em `dados/`: faça backup da pasta para não perdê-lo.
- No chat do terminal, `/alma` mostra a personalidade; `/memoria`, as anotações, o aprendido e o
  histórico. Na web, digitar `/` abre a lista de comandos; `/quieto` esconde etapas, tempos e SQL
  (fica guardado no navegador).
- Depois de cada resposta há um passo a mais (o modelo decide o que guardar), então a próxima
  pergunta espera um pouco. Um modelo pequeno pode guardar coisa errada: confira de vez em quando.
