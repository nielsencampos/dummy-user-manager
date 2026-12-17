# Mudar para o outro banco no Kubernetes

[English](switch-database-kubernetes.md) · **Português (Brasil)** · [Español (Latinoamérica)](switch-database-kubernetes.es-419.md)

Como levar uma instalação do chart Helm do PostgreSQL para o MySQL, ou de volta, com os dados: usuários, sessões, tokens
pessoais e convites. Ninguém precisa fazer login de novo. Com o Docker Compose, use
[o script](../README.pt-BR.md#com-o-docker-compose).

Quem faz o trabalho é o chart. Enquanto o `copyFrom.mode` está definido, ele roda o banco antigo ao lado do novo, e um Job que
cria as tabelas e copia tudo. As NetworkPolicies só deixam esse Job alcançar os dois. O banco antigo é apenas lido.

A API fica parada enquanto isso: cerca de um minuto com poucos usuários. A cópia em si levou de 22 a 40 segundos com 100.000 usuários.

## Antes de começar

- **A mesma versão.** Atualize o chart primeiro, no banco que você tem hoje, e só então mude.
- **Um backup** do banco antigo, como antes de qualquer mudança nele.
- **Estes comandos como nomes curtos**, para seguir os passos:

  ```bash
  alias k='kubectl --namespace dummy-user-manager'
  up() {
    helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
      --version 4.0.0 --namespace dummy-user-manager --reset-then-reuse-values --wait --timeout 20m "$@"
  }
  ```

- **O número da revisão que funciona agora**, a última do `helm history dummy-user-manager -n dummy-user-manager`: ela é o
  caminho de volta.

## Os passos

Do PostgreSQL para o MySQL, os dois no cluster. Para o sentido contrário, troque `mysql` por `postgresql` nos passos 2 e 3, e preste atenção no que o passo 4 apaga.

1. Pare a API e espere os pods dela sumirem. O que ela gravasse depois do começo da cópia ficaria para trás, então o chart
   recusa o próximo passo até lá:

   ```bash
   up --set replicaCount=0
   k wait --for=delete pod --selector app.kubernetes.io/component=api --timeout=60s
   ```

2. Suba o banco novo e copie:

   ```bash
   up --set database.engine=mysql --set copyFrom.mode=local --wait-for-jobs
   k logs --selector app.kubernetes.io/component=copy --container migrate-db
   ```

   O log tem uma linha para cada tabela e termina dizendo que cada linha foi lida de volta e comparada. O conselho dele sobre o
   `.env` é para o Docker.

   **Se este passo terminar em erro, faça o rollback** ([abaixo](#se-algo-der-errado)) e comece de novo, mesmo que o Job termine bem um pouco
   depois. Depois de um upgrade que falhou, o Helm usa os valores de antes dele, com o banco antigo.

3. Suba a API no banco novo, com o número de réplicas que você tinha:

   ```bash
   up --set copyFrom.mode= --set replicaCount=2 --set database.engine=mysql
   ```

   O banco novo aparece de novo de propósito: o chart se recusa a subir a API no outro.

4. Faça login e dê uma olhada. O banco antigo não roda mais, mas o volume e o Secret dele continuam lá. Quando tiver certeza de que
   não vai precisar deles, dá para apagar, e disso não há volta.

   Antes, veja em qual banco a API está. Este comando tem que mostrar o **novo**, `engine: mysql`, ou `engine: postgresql` no sentido contrário:

   ```bash
   helm get values dummy-user-manager --namespace dummy-user-manager --all | grep engine:
   ```

   Depois, apague o **antigo**, só com as duas linhas do seu sentido:

   ```bash
   # Do PostgreSQL para o MySQL: o antigo é o PostgreSQL
   k delete pvc data-dummy-user-manager-postgres-0
   k delete secret dummy-user-manager-postgres

   # Do MySQL para o PostgreSQL: o antigo é o MySQL
   k delete pvc data-dummy-user-manager-mysql-0
   k delete secret dummy-user-manager-mysql
   ```

## Quando um deles está fora do cluster

Os passos são os mesmos. O segundo muda, e o terceiro repete os valores de `database` e `externalDatabase` dele. Antes, crie os Secrets com a URL e a CA do banco externo, como em
[Banco externo](../README.pt-BR.md#banco-externo-databasemodeexternal).

| De | Para | O que o passo 2 define |
|---|---|---|
| No cluster | Externo | `copyFrom.mode=local`, com `database.engine`, `database.mode=external` e o `externalDatabase` do novo |
| Externo | No cluster | `copyFrom.mode=external` e o resto do `copyFrom`, com `database.engine` e `database.mode=local` |
| Externo | Externo | `copyFrom.mode=external` e o resto do `copyFrom`, com `database.engine` e o `externalDatabase` do novo |

O `copyFrom` tem as mesmas chaves do `externalDatabase`: `existingSecret`, `tls.existingSecret` e `cidrs`. Use outros nomes para os
Secrets do banco novo, para os antigos ficarem como estão.

Do PostgreSQL no cluster para um MySQL externo, por exemplo:

```bash
up --set copyFrom.mode=local --set database.engine=mysql --set database.mode=external \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.0/24}' --wait-for-jobs
```

## Se algo der errado

Até o passo 3 nada se perdeu, aconteça o que acontecer: volte para a revisão que funcionava, e a API sobe no banco
antigo, que só foi lido.

```bash
helm rollback dummy-user-manager <revisão> --namespace dummy-user-manager --wait
```

Depois do passo 3, as pessoas já gravam no banco novo, e o antigo não tem o que elas gravaram. Para voltar a partir daí, faça a mudança no
sentido contrário.

| O que você vê | O que é |
|---|---|
| `copyFrom needs the API stopped` | Faltou o passo 1, ou um pod não terminou de sair: espere por ele |
| `the Job ... has not copied the data` | O passo 3 veio cedo demais, ou a cópia falhou: o log dela diz qual dos dois. Se o Job sobrou de outra mudança, a mensagem traz o comando que o apaga |
| `the Job ... copied to ..., and database.engine is ...` | O passo 3 subiria a API no banco antigo: informe o novo de novo, com todos os valores dele |
| `The destination is not empty` no log | O banco novo tem outras linhas, muitas vezes de uma mudança antiga. As linhas nunca são misturadas: faça o rollback, apague aquele volume (passo 4) e comece de novo |
| `database.engine=... would start on an empty database` | Faltou o `copyFrom.mode` no passo 2 |
| `the URL in the Secret ... is not of ...` | O `database.engine` diz um banco e a URL diz outro |
| O Job espera e depois não consegue conectar | O banco externo: o endereço dele não está em `cidrs`, ou o firewall dele não deixa o cluster entrar |

Com o Argo CD, que renderiza sem cluster, o chart não enxerga o que está rodando, então não consegue recusar um passo
dado cedo demais: confira cada um antes do próximo.
