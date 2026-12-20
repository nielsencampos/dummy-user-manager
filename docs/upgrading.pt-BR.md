# Atualizando

[English](upgrading.md) · **Português (Brasil)** · [Español (Latinoamérica)](upgrading.es-419.md)

Como trazer uma instalação antiga para a 4.0.1, com os dados, e como voltar. Faça um backup do banco antes, como antes de qualquer atualização.

- [Da 4.0.0](#da-400): o mesmo comando, e nada a desfazer para voltar
- [Da 3.x, com Docker](#da-3x-com-docker) · [Da 3.x, com Helm](#da-3x-com-helm): um comando, e nada muda na sua configuração
- [Da 2.x](#da-2x) · [Dos manifests puros (`k8s/`)](#dos-manifests-puros-k8s): mais alguns passos

## Da 4.0.0

Nada muda na sua configuração, nos seus valores nem no schema: não há migração. Com Docker, o mesmo comando
[da 3.x](#da-3x-com-docker), e a API fica fora do ar por uns 10 segundos. Com Helm, os pods da API são trocados um de cada vez e
ninguém percebe:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **Alguns usuários podem ter que fazer login de novo, uma vez.** A 4.0.0 marcava um refresh token encerrado por um logout, uma
  senha nova, uma inativação ou um refresh recusado do mesmo jeito que um token trocado por um
  refresh, e nada os diferencia. Então, quando
  um aparelho antigo manda um desses, num refresh ou num logout, a 4.0.1 o toma por uma cópia roubada e apaga todos os refresh
  tokens daquele usuário. Acontece uma vez por usuário, já que não sobra nada para repetir, e só enquanto essas linhas existirem:
  uma senha nova, ou a expiração delas e o login seguinte, as apaga. Durante um rolling update, os pods da 4.0.0 ainda marcam algumas.
- **Um cliente que manda senhas atuais erradas agora pode bloquear a conta.** Uma senha atual errada numa troca de senha
  conta para o bloqueio, somada às senhas erradas no login.
- **Voltando para a 4.0.0:** não há nada a desfazer no banco. Com Docker, `git checkout v4.0.0` e o mesmo comando; com Helm,
  `helm rollback` para a revisão com a 4.0.0. Um número de 1.000.000 ou mais em `config`, passado com `-f`, impede a API do chart
  da 4.0.0 de subir: escreva-o entre aspas.

## Da 3.x, com Docker

Nada muda no `.env`: sem nenhuma das variáveis novas, continua a API em Python no PostgreSQL, com o mesmo
volume. Baixe o código novo e rode o mesmo comando:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Os usuários, as senhas e as sessões continuam como estavam. A API fica parada por cerca de 10 segundos. Depois disso, você
pode escolher a API em Go ou o MySQL, como em [Escolha a sua combinação](../README.pt-BR.md#escolha-a-sua-combinação).

- **Confira `BREACHED_PASSWORD_CHECK` e `LOG_LEVEL` no seu `.env`.** Na 3.x, o Compose ignorava os dois, e agora obedece. Se o seu diz `off` ou `warn`, a checagem de senhas vazadas
  passa a ficar desligada, ou a só avisar: veja se é isso mesmo que você quer. Sem essa linha, ela continua ligada.
- **Se o `migrate` parar** porque uma tabela está em uso, encerre a transação que alguém deixou aberta no banco e rode
  o comando de novo. Nada foi alterado.
- **O que é novo para quem chama a API:** um corpo com mais de 16 KiB é recusado com um 413, e cabeçalhos com mais de uns
  16 KiB, com um 400. Cada requisição não gera mais uma linha no log. Uma senha atual errada numa troca de senha conta
  para o bloqueio.
- **O servidor MCP** não faz mais login com e-mail e senha: crie um [token pessoal](api-reference.pt-BR.md#tokens-pessoais) e defina
  `DUM_API_TOKEN` na configuração do host.
- **Alguns usuários podem ter que fazer login de novo, uma vez:** a 3.x marcava os refresh tokens que encerrava, como
  [a 4.0.0 fazia](#da-400).
- **Para voltar à 3.x:** se você mudou para o MySQL, volte antes para o PostgreSQL. A versão antiga não conhece as tabelas
  novas, então desfaça-as ainda com o código novo. Isso apaga os tokens pessoais e os convites. Um usuário sem senha fica com uma que ninguém
  conhece, até um admin definir outra:

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml stop api
  docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate \
    python -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  git checkout v3.0.0
  docker compose --env-file .env -f docker/docker-compose.yml up --build
  ```

## Da 3.x, com Helm

Os seus values ficam como estão: sem nenhum dos novos, continua a API em Python no PostgreSQL. Precisa do Helm
3.14 ou mais novo:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

Os usuários, as senhas, as sessões, os Secrets gerados e o volume do PostgreSQL continuam como estavam. Depois
disso, você pode escolher a API em Go, o MySQL ou o servidor MCP, como em
[As escolhas no Kubernetes](../README.pt-BR.md#as-escolhas-no-kubernetes).

- **Quanto demora:** cerca de 35 segundos num cluster de teste. Com o PostgreSQL no cluster, o pod dele reinicia uma vez, e por
  uns 7 desses segundos ninguém faz login nem é consultado. Fora isso, os pods da 3.x recusam algumas requisições enquanto saem. Os
  próximos upgrades não têm nenhum dos dois: o banco só reinicia por uma imagem nova dele mesmo.
- **Não use `--reuse-values`:** ele deixa de fora os values que a 3.x não tinha, e o chart para, com um aviso.
- **Se um pod ficar em `Init:Error`**, provavelmente uma tabela está em uso: encerre a transação que alguém deixou aberta no
  banco, e o pod tenta de novo sozinho. O log do contêiner `migrate` dele diz o motivo, e os pods antigos
  continuam atendendo.
- **Até que todos os pods sejam novos**, não crie usuário sem senha: um pod da 3.x não sabe o que é isso.
- **O que é novo para quem chama a API, e para o servidor MCP**, é o mesmo que
  [com Docker](#da-3x-com-docker).
- **Para voltar à 3.x**, há um passo antes do `helm rollback`, que sozinho nunca termina: a versão antiga não conhece as tabelas
  novas, os pods dela ficam em `Init:Error`, e os novos continuam atendendo. (Já rodou? Os passos abaixo ainda funcionam, num pod que esteja `Running`.) Se você mudou para o MySQL, volte antes, e, se
  escolheu o Go, volte para o Python. Depois desfaça as tabelas, o que apaga os tokens pessoais e os convites, e faça o
  rollback em seguida. A API fica parada por cerca de 20 segundos:

  ```bash
  kubectl -n dummy-user-manager exec deploy/dummy-user-manager -c api -- /app/.venv/bin/python \
    -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  helm history dummy-user-manager --namespace dummy-user-manager    # a última revisão com a 3.x
  helm rollback dummy-user-manager <revisão> --namespace dummy-user-manager --wait
  ```

## Da 2.x

A 3.0.0 troca o DuckDB pelo PostgreSQL. Nada migra sozinho:

1. **Configuração:** o `DB_PATH` saiu; defina a `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). No Kubernetes, o chart Helm a monta (banco
   no cluster) ou a lê de um Secret (banco externo): veja
   [Rodando no Kubernetes](../README.pt-BR.md#rodando-no-kubernetes).
2. **Schema:** a API não cria mais as tabelas na subida. Rode o `uv run --env-file .env migrate` (Alembic) antes de
   subir a API e a cada atualização; o Compose e o init container do Kubernetes fazem isso por você.
3. **Dados:** copie os usuários e os refresh tokens do seu arquivo DuckDB, uma vez só, para o banco
   já migrado. Os IDs, os hashes das senhas e as sessões são mantidos, e rodar de novo não duplica
   nada:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   No Kubernetes, a 2.0.0 guardava o arquivo do DuckDB numa pasta `hostPath` do nó
   (`<LOCAL_PATH>/data`): copie-o de lá, ou com `kubectl cp` a partir do pod antigo, antes de apagar
   o deployment antigo. Depois, rode o comando da sua máquina, com um port-forward para o
   PostgreSQL.
4. **Rede:** a 2.0.0 não tinha NetworkPolicy; o chart cria uma para a API e outra para o PostgreSQL.
   Só a porta 8000 da API recebe tráfego, e ela só alcança o banco, o DNS e o HTTPS público (a
   checagem de senhas vazadas).
5. **Tags da imagem:** o CI não publica mais a `latest`; fixe uma versão (`:4.0.1`).
6. **Kubernetes:** os manifests do `k8s/` viraram um chart Helm; veja
   [Dos manifests puros](#dos-manifests-puros-k8s).

## Dos manifests puros (`k8s/`)

O `helm install` não adota objetos criados pelo `kubectl apply`, e os seletores de label mudaram
(para os labels padrão `app.kubernetes.io/*`), então os objetos antigos saem antes. Os dados e os
secrets ficam: o StatefulSet do chart, com a release chamada `dummy-user-manager`, usa o mesmo
volume `data-dummy-user-manager-postgres-0`.

```bash
# Tudo menos os Secrets e o volume do PostgreSQL (o StatefulSet deixa os claims para trás)
kubectl -n dummy-user-manager delete --ignore-not-found deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# O mesmo nome de release e os Secrets antigos: mesma senha, mesma chave JWT (ninguém é
# deslogado). O chart monta a DATABASE_URL sozinho; a do Secret antigo é sobrescrita.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/nielsencampos/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

A API fica fora do ar entre o delete e o rollout. O namespace mantém os labels dele; se os do
Pod Security ainda não estiverem lá, adicione-os (veja
[Rodando no Kubernetes](../README.pt-BR.md#rodando-no-kubernetes)).

Quem vem direto da 2.0.0 ainda não tem o Secret do PostgreSQL: deixe de fora as duas linhas
`postgresql.auth`, e o chart gera a senha. Antes disso, copie o arquivo do DuckDB para fora, como em
[Da 2.x](#da-2x).
