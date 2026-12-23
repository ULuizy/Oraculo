# Conector do Oráculo

Serve para PostgreSQL, MySQL, MariaDB e SQL Server.

Um programa pequeno que roda **ao lado do banco**. O Oráculo manda uma consulta por HTTPS, ele executa só
em modo de leitura e devolve as linhas. Não abre a porta do banco, e a senha do banco não sai deste servidor.

**Precisa de:** Docker e um site com HTTPS neste servidor.

## Instalar

1. **Copie esta pasta** para o servidor, ao lado do `docker-compose.yml`, com o nome `oraculo-conector`.

2. **Crie um usuário que só lê** no banco. Libere só as tabelas que a IA pode consultar.

   PostgreSQL:

   ```sql
   CREATE ROLE oraculo_leitura LOGIN PASSWORD 'troque-esta-senha';
   GRANT USAGE ON SCHEMA public TO oraculo_leitura;
   GRANT SELECT ON tabela1, tabela2 TO oraculo_leitura;
   ```

   MySQL ou MariaDB (uma linha de GRANT para cada tabela):

   ```sql
   CREATE USER 'oraculo_leitura'@'%' IDENTIFIED BY 'troque-esta-senha';
   GRANT SELECT ON nome_do_banco.tabela1 TO 'oraculo_leitura'@'%';
   ```

   SQL Server (o CREATE USER e os GRANT, dentro do banco da empresa):

   ```sql
   CREATE LOGIN oraculo_leitura WITH PASSWORD = 'Troque-esta-senha1';
   CREATE USER oraculo_leitura FOR LOGIN oraculo_leitura;
   GRANT SELECT ON dbo.tabela1 TO oraculo_leitura;
   ```

   Não use o dono do banco: o Oráculo recusa usuário que possa escrever.

3. **Crie o `.env`**: copie `exemplo.env` para `.env`, nesta pasta, e preencha. A chave é a que a tela do Oráculo
   gerou, `BANCO_TIPO` diz qual é o banco e `BANCO_HOST` é o nome do serviço dele no compose. Depois, `chmod 600 .env`, e deixe-o fora do git.

4. **Ligue**: junte o bloco de `docker-compose.exemplo.yml` ao seu compose e rode

   ```
   docker compose up -d --build oraculo-conector
   docker compose logs oraculo-conector
   ```

   Deve aparecer "Conector ligado, e o banco abriu.". O banco não reinicia. Se o seu deploy usa outros arquivos
   (`-f`) ou apaga serviços que não conhece, inclua o Conector nele também.

5. **Ponha um caminho no site**, dentro do bloco `server` que tem o HTTPS (exemplo para Nginx):

   ```nginx
   location = /oraculo-conector {
       proxy_pass http://127.0.0.1:8070;
       proxy_read_timeout 60s;
   }
   ```

   Se o Nginx também roda no Docker, use `http://oraculo-conector:8070` e deixe os dois na mesma rede.
   Confira com `nginx -t` antes de recarregar.

6. **Teste no navegador**: `https://SEU-SITE/oraculo-conector` deve mostrar "O Conector do Oráculo está ligado.".

7. **No Oráculo**: Empresa > Banco de dados > Conector. Escolha o mesmo banco, cole esse endereço, teste e conecte.

## Se não funcionar

| O que aparece | O que fazer |
|---|---|
| "o banco não abriu" | veja `docker compose logs oraculo-conector`: o motivo está lá. Costuma ser `BANCO_HOST` ou a senha |
| "o banco dele é de outro tipo" | o banco escolhido na tela e o `BANCO_TIPO` do `.env` precisam ser o mesmo |
| "A chave não confere" | a chave do `.env` e a da tela precisam ser iguais; depois de mudar o `.env`, rode o `up -d` de novo |
| erro 502 no site | o Conector está desligado |
| erro 404 no site | o caminho do passo 5 não foi criado, ou o Nginx não foi recarregado |

## Segurança

- Só responde a quem tem a chave. Se ela vazar, gere outra na tela e troque no `.env`.
- Uma consulta por vez, só leitura, até 15 segundos. O usuário que só lê é a segunda trava: não pule o passo 2.
- O registro não guarda consultas nem dados.
- Se o banco estiver em outra máquina, ponha `BANCO_SSL=sim`. Se ele usa certificado próprio, deixe o arquivo ao alcance do
  container (`volumes`) e diga o caminho em `BANCO_CERTIFICADO`. Sem SSL, o Conector recusa banco que esteja na internet.
- No SQL Server não existe sessão só de leitura: ali, o usuário que só lê é a trava principal.
