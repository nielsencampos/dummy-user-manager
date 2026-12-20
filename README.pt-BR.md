<p align="center">
  <img src="assets/logo.svg" alt="Logo do Dummy User Manager: um pato de borracha amarelo, de gravata, ao lado da escolha: Python ou Go, PostgreSQL ou MySQL" width="640">
</p>

# Dummy User Manager

[English](README.md) · **Português (Brasil)** · [Español (Latinoamérica)](README.es-419.md)

> **Ninguém precisa de mais um gerenciador de usuários. Até ver este.**

Escolha a API: Python ou Go. Escolha o banco: PostgreSQL ou MySQL, local ou externo. Toda combinação dá as mesmas respostas, e mais de 1.400 requisições gravadas conferem isso.
Pronto para o Docker Compose e o Kubernetes, com Helm e Terraform. Exagero de propósito.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Versão](https://img.shields.io/github/v/release/nielsencampos/dummy-user-manager?label=vers%C3%A3o)](https://github.com/nielsencampos/dummy-user-manager/releases)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue)](LICENSE)

[Comece aqui](#primeiros-passos) · [Leia no site, com busca](https://nielsencampos.github.io/dummy-user-manager/pt-br/) · [Por que tanta coisa?](docs/xok.pt-BR.md)

*O pato mais poliglota do GitHub: fala Python e Go, PostgreSQL e MySQL, e faz quá, quack e cuac sem sotaque. Também é perfeccionista: só entra na lagoa depois que o CI fica verde.*

## O que é isto?

Uma API REST pequena de gestão de usuários: pessoas, senhas e dois papéis, admin e usuário. São quatro tabelas e 21 endpoints. O que faz diferença é o que vem em volta:

- **Login que aguenta o mundo real:** tokens JWT curtos que se renovam, bloqueio depois de cinco senhas erradas e recusa de senhas que já vazaram.
- **Tokens pessoais** para programas, e **convites** para cada pessoa escolher a própria senha.
- **Um contrato que vale para as duas APIs**, a de Python (FastAPI) e a de Go (só a biblioteca padrão para o HTTP): um arquivo [OpenAPI](api/openapi.yaml) e as [requisições gravadas](docs/architecture.pt-BR.md#como-sabemos-que-as-duas-apis-são-iguais), com a resposta exata de cada uma.
- **Regras de rede no Kubernetes** (NetworkPolicies) [testadas de verdade](#infraestrutura), e [testes com pytest e Go](docs/quality.pt-BR.md) nos dois bancos.
- **Um servidor MCP**, para o Claude Code ou outro assistente consultar usuários e, se você deixar, alterá-los.

**Para quem é?** Para quem quer aprender com um exemplo completo que dá para ler, para quem precisa de um ponto de partida (o repositório é um [template](#usando-como-template)) e para quem quer testar alguma coisa contra uma API de verdade.

**Precisava de tudo isso?** Não. Para um punhado de usuários, uma tabela e uma tarde resolveriam. [Aqui está o porquê](docs/xok.pt-BR.md), com o que basta para a maioria dos projetos.

### Sumário

- **Instalar:** [Primeiros passos](#primeiros-passos) · [Escolha a sua combinação](#escolha-a-sua-combinação) · [Com Docker](#rodando-com-docker) · [A partir do código](#rodando-a-partir-do-código) · [No Kubernetes](#rodando-no-kubernetes)
- **Usar:** [Configuração](#configuração) · [Atualizando](#atualizando) · [Mudando para o outro banco](#mudando-para-o-outro-banco) · [Servidor MCP](#servidor-mcp)
- **Antes de abrir para o mundo:** [Segurança](#segurança)
- **Ir além:** [Infraestrutura](#infraestrutura) · [Usando como template](#usando-como-template) · [Documentação](#documentação)

## Primeiros passos

Você só precisa do Git e do Docker, com o Compose 2.24 ou mais novo.

```bash
git clone https://github.com/nielsencampos/dummy-user-manager.git && cd dummy-user-manager
cp docker/examples/python-postgresql.env .env   # agora preencha as cinco linhas vazias dele
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

As cinco linhas do `.env`:

- **`JWT_SECRET_KEY` e `POSTGRES_PASSWORD`:** rode `openssl rand -hex 32` duas vezes, uma para cada.
- **`ADMIN_NAME`, `ADMIN_EMAIL` e `ADMIN_PASSWORD`:** é com eles que você vai entrar. O nome precisa de sobrenome. A senha, de 8 a 32 caracteres, com maiúscula,
  minúscula, número e símbolo. Escreva a senha entre aspas simples: sem elas, o Compose lê um `$` como o começo de uma variável.

Abra <http://localhost:8000/docs>, clique em **Authorize** e entre com o e-mail (no campo `username`) e a senha. Pronto, a API é sua.

Quer companhia? Em outro terminal, este comando cria 26 usuários inventados, um para cada letra do alfabeto. As senhas deles são públicas, então é só para brincar na sua máquina:

```bash
docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate seed
```

## Escolha a sua combinação

Todas fazem o mesmo, e dá para mudar de ideia depois.

| API | Banco | Com Docker, copie para `.env` | No Kubernetes, acrescente ao `helm install` |
|---|---|---|---|
| Python | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env) | nada, é o padrão |
| Python | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) | `--set database.engine=mysql` |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) | `--set api.implementation=go` |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) | `--set api.implementation=go --set database.engine=mysql` |
| qualquer uma | um que já roda em outro lugar | `DUM_DATABASE=external` e a [`DATABASE_URL`](#um-banco-externo-com-docker) | `--set database.mode=external` e [um Secret com a URL](#banco-externo-databasemodeexternal) |

- **Na dúvida**, fique com a primeira linha.
- **Python ou Go?** A de Python é a melhor para ler e mexer: no Docker, ela recarrega sozinha quando você muda o código. A de Go é para máquina pequena.
- **PostgreSQL ou MySQL?** O que você já conhece. Sem preferência, PostgreSQL, que ocupa bem menos. São sempre o PostgreSQL 19 e o MySQL 9.7 LTS. O MariaDB não é suportado.

Parado, cada um ocupa mais ou menos isto:

| | Memória | Imagem |
|---|---|---|
| API em Python | 100 MB (150 no Docker Compose, pela recarga automática) | 480 MB |
| API em Go | menos de 20 MB | 18 MB |
| PostgreSQL | 35 a 60 MB | a oficial |
| MySQL | 450 a 500 MB | a oficial |
| Servidor MCP, opcional | 75 MB | 345 MB |

## Rodando com Docker

O `.env` decide o que sobe:

| No `.env` | Valores | O que decide |
|---|---|---|
| `DUM_API` | `python` (padrão), `go` | A API |
| `DUM_DATABASE` | `postgresql` (padrão), `mysql`, `external` | O banco: um contêiner aqui ou um que já roda em outro lugar |
| `COMPOSE_PROFILES` | vazio (padrão), `mcp` | Se o [servidor MCP](#servidor-mcp) também sobe. Ele precisa ainda da `DUM_MCP_STATE_KEY`, um segredo aleatório |

- **Para trocar de API**, mude o `DUM_API` e rode o mesmo comando. Os usuários, as senhas e as sessões ficam no banco.
- **Para trocar de banco**, não mude só o `.env`: o outro começaria vazio. [Um script leva os dados](#mudando-para-o-outro-banco).
- **Os dados** ficam num volume, `pgdata` ou `mysqldata`. O `down` mantém o volume. O `down -v` apaga tudo.
- **O `--env-file .env` é sempre necessário:** as senhas só estão escritas ali.
- **A porta 8000 fica aberta para a sua rede**, sem HTTPS. Leia [o que fica com você](#o-que-fica-com-você) antes de usar numa máquina que outras pessoas alcançam.
- **Depois do primeiro login**, tire as três linhas `ADMIN_*` do `.env`.

### Um banco externo, com Docker

Defina `DUM_DATABASE=external` e a URL inteira. O começo dela já diz qual é o banco:

```bash
DATABASE_URL=postgresql://user:password@db.example.com:5432/dummy_user_manager
DATABASE_URL=mysql://user:password@db.example.com:3306/dummy_user_manager
```

- **Use só letras e números na senha**, ou codifique a senha para URL.
- **`127.0.0.1` não serve aqui:** num contêiner, ele é o próprio contêiner, e não a sua máquina.
- **Confira o certificado do servidor:** `PGSSLMODE=verify-full` e `PGSSLROOTCERT` no PostgreSQL, ou `MYSQL_SSL_CA` no MySQL, com o caminho absoluto do arquivo da CA. Sem
  isso, nada prova que o servidor é o certo. A URL do MySQL não aceita opções, e um MySQL sem TLS é recusado.

## Rodando a partir do código

Para mexer na API em Python. Precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/), do Python 3.13 ou mais novo e do Docker, para o banco.

```bash
uv sync
cp .env.example .env            # preencha JWT_SECRET_KEY e POSTGRES_PASSWORD

docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
uv run --env-file .env migrate        # cria as tabelas; rode de novo a cada atualização
uv run --env-file .env create-admin   # pergunta nome, e-mail e senha
uv run serve                          # http://localhost:8000
```

- **No MySQL:** no `.env`, defina `DUM_DATABASE=mysql` e `MYSQL_PASSWORD`, e use a linha `DATABASE_URL` do MySQL no lugar da do PostgreSQL: ela já está lá, comentada. Depois, `up -d mysql` no lugar de
  `up -d postgres`.
- **A API em Go** está em [`go/`](go). Com as tabelas já criadas, `(cd go && go run ./cmd/api)` a inicia. Ela lê as variáveis do ambiente, nunca o `.env`.
- **Se o `migrate` parar**, rode de novo: ele termina o que faltou. Se a mensagem falar de uma tabela em uso, encerre antes a transação que alguém deixou aberta no banco.

Os outros comandos: `uv run --env-file .env seed` cria os 26 usuários inventados, e `uv run clean` apaga os caches e os logs do projeto. Os testes estão em [Qualidade](docs/quality.pt-BR.md).

## Rodando no Kubernetes

Precisa do Helm 3.14 e do Kubernetes 1.29, ou mais novos.

```bash
# O namespace, que só aceita pods restritos
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# A chave da API e o primeiro admin, num arquivo, para nenhum segredo ficar num comando
umask 077
cat > api.env <<EOF
JWT_SECRET_KEY=$(openssl rand -hex 32)
ADMIN_NAME=Ana Admin
ADMIN_EMAIL=ana@example.com
ADMIN_PASSWORD=$(openssl rand -hex 12)Aa!1
EOF
grep ADMIN_PASSWORD api.env   # guarde: é com ela que você entra
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Abra http://127.0.0.1:8000/docs e entre
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

- **Depois que o admin existir**, tire as chaves `ADMIN_*` do Secret. Se você instalou sem essas chaves, as notas que o Helm mostra no fim dizem como criar o admin.
- **Se um pod ficar em `Init:Error`**, o motivo está em `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **A API roda em duas réplicas** e é atualizada sem sair do ar. Cada pod cria ou atualiza as tabelas antes de subir, um de cada vez.
- **As regras de rede** já vêm ligadas: cada pod só alcança o que precisa. Elas dependem de um plugin de rede que as aplique.

### As escolhas no Kubernetes

| Value | No Docker é | Valores |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (padrão), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (padrão), `mysql`. Para um banco externo, o que a URL dele diz |
| `database.mode` | `DUM_DATABASE=external` | `local` (padrão), no cluster; `external`, um que já roda em outro lugar |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (padrão), `true`: roda também o [servidor MCP](docs/mcp-server.pt-BR.md#como-rodar-como-serviço) |
| `auth.existingSecret` | `JWT_SECRET_KEY` e `ADMIN_*` | O Secret criado acima. Vazio: o chart gera a chave |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | Um Secret com a senha. Vazio: o chart gera |
| `externalDatabase.existingSecret` | `DATABASE_URL` | Um Secret com a URL inteira |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | Um Secret com a CA do servidor |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | Os nomes públicos do servidor MCP |
| `config` | as variáveis de mesmo nome | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` e as outras de [Configuração](#configuração) |

Todos os values estão explicados no [`values.yaml`](charts/dummy-user-manager/values.yaml), inclusive a memória e a CPU de cada pod. Um erro de digitação ou duas escolhas que não combinam
param a instalação com uma mensagem.

**Para mudar uma escolha depois**, faça um upgrade só com ela. O resto fica como estava, e de uma API para a outra nenhuma requisição se perde:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --wait \
  --reset-then-reuse-values --set api.implementation=go
```

Trocar de banco é diferente, porque o outro começa vazio: [estes são os passos](docs/switch-database-kubernetes.pt-BR.md).

### Banco no cluster (`database.mode=local`, o padrão)

Um pod, com um volume de 1 GiB na StorageClass padrão do cluster (sem uma, o volume fica em `Pending`). Serve para uma demonstração: não há réplica, failover nem backup. Para valer, use um banco gerenciado ou um operator como o
[CloudNativePG](https://cloudnative-pg.io/), no modo externo.

- **Os dados e a senha sobrevivem ao `helm uninstall`.** Apagar o namespace apaga tudo.
- **Com Argo CD ou `helm template`, crie todos os Secrets você mesmo.** Eles renderizam sem olhar o cluster, então gerariam segredos novos a cada vez:

  ```bash
  umask 077
  echo "postgres-password=$(openssl rand -hex 24)" > database.env   # ou mysql-password=
  kubectl -n dummy-user-manager create secret generic dum-password --from-env-file=database.env
  echo "DUM_MCP_STATE_KEY=$(openssl rand -hex 32)" > mcp.env        # só com mcp.enabled
  kubectl -n dummy-user-manager create secret generic dum-mcp --from-env-file=mcp.env
  rm database.env mcp.env

  # e depois, junto do auth.existingSecret=dum-api:
  #   --set postgresql.auth.existingSecret=dum-password   (ou mysql.auth.existingSecret)
  #   --set mcp.existingSecret=dum-mcp
  ```

  A senha do banco entra numa URL como está: use só letras e números.

### Banco externo (`database.mode=external`)

Para um banco gerenciado, um operator ou qualquer outro que já exista. Na AWS, siga [EKS e RDS](docs/eks-rds.pt-BR.md).

```bash
# url.env tem uma linha só, com a URL inteira (ou mysql:// e a porta 3306):
#   database-url=postgresql://dum:<senha>@db.example.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# A CA que assinou o certificado do servidor
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **Certificado:** com a CA, a API e as migrations conferem o certificado e o nome do servidor. Sem ela, nada prova que ele é o certo: serve para um teste, não para produção. Não ponha
  `sslmode` na URL do PostgreSQL, porque ele teria precedência.
- **Rede:** a API só alcança o banco nos endereços de `externalDatabase.cidrs`, que são obrigatórios. Valem IPs, nunca nomes: se o endereço do seu banco muda, informe as sub-redes dele.
  Para outra porta, `externalDatabase.port`.

## Configuração

Tudo vem de variáveis de ambiente. O Docker Compose e o `uv run serve` leem o `.env`, que tem um [exemplo comentado](.env.example). No Kubernetes, elas vão em `config`, e os segredos, em Secrets.

| Variável | Padrão | Para que serve |
|----------|--------|-----------|
| `DATABASE_URL` | **obrigatória** | O banco: `postgresql://user:password@host:5432/database` ou `mysql://user:password@host:3306/database`. Só letras e números na senha, ou codifique-a para URL. Com um banco no contêiner, o Compose a monta sozinho. `options` numa URL do PostgreSQL é ignorado, com um aviso no log |
| `JWT_SECRET_KEY` | **obrigatória** | A chave que assina os tokens, com pelo menos 32 caracteres. Se ela mudar, os access tokens deixam de valer |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | vazio | Criam esse admin quando a API sobe e ainda não existe nenhum |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Quantos minutos vive um access token. No máximo, cem anos (52.560.000) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Quantos dias vive um refresh token. No máximo, cem anos (36.500) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Senhas erradas seguidas até bloquear o usuário. O último admin que consegue entrar nunca é bloqueado |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Recusa uma senha nova que já vazou. `warn` só avisa no log, e `off` desliga. Precisa de saída HTTPS para `api.pwnedpasswords.com`; sem ela, a senha passa, com um aviso no log |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` ou `WARNING` |
| `LOGS_PATH` | a pasta `logs/` do projeto | Onde a API em Python grava os arquivos de log. A de Go só escreve na saída padrão |
| `HOST` | `127.0.0.1` | Onde a API escuta: só nesta máquina. O Docker usa `0.0.0.0`, e o chart, `::`, que são todos os endereços, IPv4 e IPv6 |
| `PORT` | `8000` | A porta, de 1 a 65535 |
| `RELOAD` | `false` | Recarrega a API em Python quando o código muda. Só para desenvolver |
| `MYSQL_SSL_CA` | vazio | A CA de um MySQL externo. Com ela, o certificado e o nome do servidor são conferidos. No PostgreSQL, são `PGSSLMODE` e `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | vazio | Só com Docker: a senha do banco no contêiner. Só letras e números |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, vazio | Só com Docker: [o que ele sobe](#rodando-com-docker) |
| `SOURCE_DATABASE_URL` | vazio | Só para [copiar os dados à mão](docs/switch-database.pt-BR.md#à-mão): o banco de origem |

As do servidor MCP estão [na página dele](docs/mcp-server.pt-BR.md#configuração).

## Atualizando

Da 3.x para a 4.0.1, os seus valores ficam como estão: sem nenhum dos novos, continua a API em Python no PostgreSQL, com os mesmos usuários, senhas e sessões.

Com Docker, a API fica parada por uns 10 segundos:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Com Helm, leva uns 35 segundos. Precisa do Helm 3.14, e nunca use `--reuse-values`:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **Vem da 4.0.0?** O mesmo comando, e nada mais muda. Alguns usuários podem ter que fazer login de novo, uma vez.
- **Usa o servidor MCP?** Ele não faz mais login com e-mail e senha. Crie um [token pessoal](docs/api-reference.pt-BR.md#tokens-pessoais) e defina o `DUM_API_TOKEN`.
- **Vai voltar à 3.x?** Há um passo antes, para desfazer as tabelas novas. Sem ele, a versão antiga não sobe.
- **Vem da 2.x, ou dos manifests de `k8s/`?** Esses precisam de mais passos, e os dados vão junto.

**Leia [Atualizando](docs/upgrading.pt-BR.md) antes de começar:** lá estão a volta, o que fazer se algo parar no meio e o que muda para quem chama a API.

## Mudando para o outro banco

Do PostgreSQL para o MySQL, ou de volta, com tudo: usuários, senhas, sessões, tokens e convites. Ninguém precisa fazer login de novo.

### Com o Docker Compose

Com a API rodando:

```bash
scripts/switch_database.sh local      # para o outro banco, em um contêiner aqui
scripts/switch_database.sh external   # para um que roda em outro lugar: ele pede a URL
```

- **Ele pergunta uma vez**, depois de conferir tudo com a API ainda no ar. Com poucos usuários, ela para por uns 10 segundos (o script avisa 30, por garantia).
- **Se algo falhar, tudo volta sozinho ao banco antigo**, que só é lido e nunca é apagado.

[Mudar para o outro banco](docs/switch-database.pt-BR.md) tem os detalhes e os passos à mão, para quem não usa o Compose. [No Kubernetes](docs/switch-database-kubernetes.pt-BR.md), quem faz a mudança é o chart.

## Servidor MCP

Com ele, um assistente de IA consulta os usuários e, se você permitir, altera. É um cliente da API como qualquer outro: todas as regras valem para ele, e nenhuma senha passa pelo modelo.

1. Faça login na API e crie um [token pessoal](docs/api-reference.pt-BR.md#tokens-pessoais). O escopo `read` basta para consultar.
2. Ponha isto no `.mcp.json` do seu projeto, para o Claude Code, ou no `claude_desktop_config.json`, para o Claude Desktop:

   ```json
   {
     "mcpServers": {
       "dummy-user-manager": {
         "command": "docker",
         "args": [
           "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
           "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
           "ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.1"
         ],
         "env": {
           "DUM_API_URL": "http://host.docker.internal:8000",
           "DUM_API_ALLOW_PRIVATE_HTTP": "true",
           "DUM_API_TOKEN": "dum_pat_..."
         }
       }
     }
   }
   ```

3. Pergunte: "quantos usuários estão bloqueados?"

- **Com um token `read:write` de um admin**, ele também cria, edita, inativa e reativa usuários, e muda papéis. Antes de mudar quem consegue entrar, ele pergunta a você, e o modelo não pode responder no seu lugar.
- **Não faça commit desse arquivo:** quem tiver o token pode usar a API como você.

[Servidor MCP](docs/mcp-server.pt-BR.md) tem cada ferramenta, como rodar sem Docker ou como um serviço para várias pessoas, e as [notas de segurança](docs/mcp-server.pt-BR.md#notas-de-segurança).

## Segurança

Não existe solução sem falhas. Este projeto faz o possível para evitar cada uma, encontrar cedo as que escaparem e limitar o estrago. As que conhecemos estão escritas nos
[limites conhecidos](docs/architecture.pt-BR.md#limites-conhecidos). Achou outra? [Conte em particular](SECURITY.pt-BR.md).

### O que fica com você

A API não faz nada disto. Cuide de cada item antes de abri-la para a internet, no ingress, no gateway ou no proxy que fica na frente dela:

- **HTTPS, com HSTS.** A API só fala HTTP puro: sem isto, as senhas e os tokens passam abertos pela rede.
- **Limite de requisições por IP**, principalmente em `/auth/token` e `/auth/refresh`. Sem ele:
  - alguém pode bloquear contas em massa, errando senhas de propósito;
  - a conta do último admin que consegue entrar, que nunca é bloqueada, pode ser atacada por tentativa e erro. Fique de olho em `Last usable admin not blocked` no log;
  - milhares de requisições ao mesmo tempo podem encher a memória, mesmo sem login.
- **Um tempo limite para clientes lentos.** A API em Python espera para sempre por uma requisição que nunca termina. O nginx, por exemplo, desiste depois de 60 segundos.
- **Uma senha nova antes de desbloquear alguém**, depois de um ataque. O bloqueio impede o login, não as tentativas: quem acerta a senha de um usuário bloqueado recebe a resposta de que ele está bloqueado.
- **Backup do banco**, se os dados importam.
- **Nunca rode o `seed` num servidor público:** as senhas dos 26 usuários estão no código.

### O que o projeto já faz

- **Senhas:** guardadas só como hash bcrypt. Cada senha nova é comparada com as que já vazaram, enviando só 5 caracteres de um hash. Nada disso vai para o log.
- **Login:** um e-mail desconhecido e uma senha errada recebem a mesma resposta, então ninguém descobre por ali quem tem conta.
- **Tokens e convites:** só o hash fica no banco. O usuário é lido de novo a cada requisição, então bloquear ou inativar alguém corta o acesso na hora.
- **Respostas:** todas levam `X-Content-Type-Options`, `X-Frame-Options` e `Referrer-Policy`. As de JSON têm uma `Content-Security-Policy` que não libera nada, e as de `/auth` e `/users`, `no-store`. Um corpo com mais de 16 KiB é recusado, e cabeçalhos com mais de uns 16 KiB também.
- **Banco:** todo valor vai como parâmetro, nunca no texto do SQL. A `DATABASE_URL` nunca aparece no log nem num erro.
- **Contêineres:** as nossas imagens rodam sem root. No Kubernetes, todos os pods, inclusive os dos bancos, seguem o perfil `restricted`: sem privilégios extras e com o disco só para leitura.
- **Rede no Kubernetes:** só a API alcança o banco, e o banco não alcança nada. A API só sai para o DNS, o banco e o HTTPS da internet. Para deixar só o `api.pwnedpasswords.com`, veja
  [como apertar a saída](docs/infrastructure.pt-BR.md#como-apertar-a-saída-da-api).
- **Versões:** imagens fixadas por digest e actions por commit. Nada muda sozinho.

## Infraestrutura

- **Um cluster descartável na sua máquina**, com kind e Terraform, para testar o chart.
- **Uma checagem das regras de rede**, que instala as 8 combinações, tenta o que deveria falhar, depois apaga as regras e vê funcionar.
- **As configurações deste repositório no GitHub**, também em Terraform.

[Infraestrutura](docs/infrastructure.pt-BR.md) mostra como usar cada um. Para a nuvem, há um guia de [EKS e RDS](docs/eks-rds.pt-BR.md).

## Usando como template

Clique em **Use this template**, no topo da página do GitHub, e você recebe um repositório com todos os arquivos e nada do histórico. Alguns ainda citam este projeto e quem cuida dele:
[a lista do que mudar](docs/template.pt-BR.md) leva você por cada um. E fique à vontade para tirar o que não usar.

## Documentação

Tudo se lê aqui ou [no site](https://nielsencampos.github.io/dummy-user-manager/pt-br/), que tem busca.

**Para usar**

- [Referência da API](docs/api-reference.pt-BR.md): cada rota, com exemplos, as regras e os erros
- [Atualizando](docs/upgrading.pt-BR.md): da 3.x, da 2.x, e como voltar
- [Mudar para o outro banco](docs/switch-database.pt-BR.md), e [no Kubernetes](docs/switch-database-kubernetes.pt-BR.md)
- [Servidor MCP](docs/mcp-server.pt-BR.md): as ferramentas, as configurações e o serviço
- [EKS e RDS](docs/eks-rds.pt-BR.md): o chart na AWS, com um banco gerenciado
- [Infraestrutura](docs/infrastructure.pt-BR.md): o cluster de teste, as regras de rede e o GitHub em Terraform
- [Usando como template](docs/template.pt-BR.md): o que mudar na sua cópia

**Para entender**

- [Arquitetura](docs/architecture.pt-BR.md): como tudo se encaixa, com diagramas, e os limites conhecidos
- [Decisões](docs/adr/README.pt-BR.md): por que é assim, e quanto custou cada escolha
- [Modelo de dados](docs/data-model.pt-BR.md): cada tabela e coluna do banco
- [Mapa do projeto](docs/tree.pt-BR.md): para que serve cada arquivo. Primeira vez no código? [Siga um login](docs/tree.pt-BR.md#siga-um-login)
- [Qualidade](docs/quality.pt-BR.md): os testes, o QA e como rodar cada checagem
- [O contrato](docs/contract.md): o que as duas APIs devem responder (em inglês)

**Por que tanto?**

<a href="docs/xok.pt-BR.md"><img src="assets/xok.svg" alt="Selo XOK: um raio acerta um pato de borracha amarelo, que não tira a gravata, dentro de um selo escrito eXtreme OverKill engineering" width="150"></a>

[XGH, CI/CD e XOK](docs/xok.pt-BR.md): o XGH é fazer de menos. O XOK, *eXtreme OverKill engineering*, é a nossa resposta: fazer demais, de propósito. A página tem o manifesto, as histórias e a parte que
serve para todo mundo: **o que basta para a maioria dos projetos**. Leve os padrões, deixe o exagero.

## Apoio e licença

O projeto é livre, sob a licença [MIT](LICENSE). Se ele foi útil, dá para [patrocinar no GitHub](https://github.com/sponsors/nielsencampos). Feito com o [Claude Code](https://claude.com/claude-code).

## Achou que exageramos? Dá para piorar.

Este projeto já tem duas APIs, dois bancos e um pato de gravata. Se você sabe como deixá-lo ainda mais **OverKill**, abra uma [issue](../../issues) ou mande um PR: a próxima versão pode levar a sua assinatura.

E não precisa de nada grandioso. Corrigir uma vírgula, apontar uma frase confusa ou fazer uma pergunta também é contribuir. Para uma ideia grande, comece por uma issue, e a gente conversa antes de você
gastar o seu fim de semana. O [CONTRIBUTING](CONTRIBUTING.pt-BR.md) mostra o caminho.

*Só não vale deploy na sexta à noite.* 🦆
