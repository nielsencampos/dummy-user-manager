# Mudar para o outro banco

[English](switch-database.md) · **Português (Brasil)** · [Español (Latinoamérica)](switch-database.es-419.md)

O `migrate-db` copia todos os dados do PostgreSQL para o MySQL, ou do MySQL para o PostgreSQL: usuários,
refresh tokens, tokens pessoais e convites, com os mesmos IDs, hashes de senha, estados e datas. Ninguém
precisa fazer login de novo nem pedir outro token, desde que a `JWT_SECRET_KEY` continue a mesma.

No Kubernetes, quem faz isso é o chart: [estes são os passos](switch-database-kubernetes.pt-BR.md).

## Com o Docker Compose

Com a API rodando, um script faz a mudança inteira:

```bash
scripts/switch_database.sh local      # para o outro banco, em um contêiner aqui
scripts/switch_database.sh external   # para um que roda em outro lugar: ele pede a URL
```

- **O que ele faz:** sobe o banco novo, cria as tabelas e faz todas as checagens com a API ainda no ar.
  Depois diz quanto tempo a API vai ficar parada e pergunta uma vez. Se você disser que sim, ele para a API, copia os
  dados, compara cada linha, aponta o `.env` para o banco novo e sobe a API nele.
- **Se algo falhar**, ou se você interromper o script, o `.env` volta ao que era e a API sobe no banco antigo.
  A única exceção: se alguém já gravou algo no banco novo, ela fica nele, porque voltar perderia essa
  gravação.
- **O banco antigo só é lido e nunca é apagado.** No fim, o script para o contêiner dele e diz onde estão
  os dados.
- **A URL** é digitada e não aparece na tela, ou vem de um arquivo com `--url-file`. Ela nunca é um argumento: outros
  usuários da máquina poderiam ver. Se o certificado do servidor novo precisa ser conferido, defina antes a CA no `.env`,
  como em [Um banco externo, com Docker](../README.pt-BR.md#um-banco-externo-com-docker).
- **Para voltar mais tarde:** o banco antigo ainda tem os dados antigos, e as linhas nunca são misturadas. Por isso o script
  recusa a mudança e mostra o comando que apaga esse banco.
- **Quanto tempo leva:** com poucos usuários, cerca de 10 segundos sem a API. A cópia em si levou de 22 a 40 segundos com
  100.000 usuários e 360.000 tokens e convites.

## À mão

1. Pare a API, com todas as réplicas. O que ela gravar depois do início da cópia fica para trás.
2. No `.env`, renomeie a linha da `DATABASE_URL` para `SOURCE_DATABASE_URL` e escreva uma nova `DATABASE_URL`,
   com o banco novo e vazio. Se a linha antiga nunca foi alterada, ela usa a `POSTGRES_PASSWORD`: mantenha essa também.
3. Crie o schema, confira e copie:

   ```bash
   uv run --env-file .env migrate              # o schema, no banco novo
   uv run --env-file .env migrate-db --check   # todas as checagens, sem gravar nada
   uv run --env-file .env migrate-db           # a cópia
   ```

4. Suba a API, veja se está tudo funcionando e tire a `SOURCE_DATABASE_URL` do `.env`: ela ainda tem a senha do
   banco antigo.

- **Tudo ou nada:** a cópia é uma transação só e, antes do commit, cada linha é lida de volta e
  comparada. O banco antigo só é lido, então para desfazer a mudança basta a URL antiga, mas as
  gravações feitas no novo desde então ficam só nele.
- **Rodando de novo:** se o banco novo já tem as mesmas linhas, sem nenhuma diferença, não há nada a fazer e o código
  de saída é 0. Se tem qualquer outra coisa, a cópia é recusada: as linhas nunca são misturadas. Basta um
  login no banco novo para isso acontecer, porque ele grava um token.
- **Subiu a API cedo demais?** Com as variáveis `ADMIN_*` definidas, ela cria um admin, e o banco novo deixa
  de estar vazio. Apague o banco, crie de novo e volte ao passo 3.
- **Mesma versão:** os dois bancos precisam do schema da versão que você está rodando. Se o antigo estiver
  atrasado, rode o `migrate` nele primeiro.
- **O que não cabe:** o PostgreSQL não limita o tamanho de um texto, e o MySQL limita. Um valor grande demais é
  recusado antes de qualquer gravação, e o erro traz a coluna e o ID da linha, nunca o valor. Nada que a
  API aceita é grande demais.
- **Códigos de saída**, também com `--check`: 0 quando as linhas foram copiadas, podem ser ou já estavam lá; 1
  quando a cópia foi recusada ou falhou; 2 para uma opção que não existe.
- **Dois bancos do mesmo tipo:** use `pg_dump` ou `mysqldump`.
