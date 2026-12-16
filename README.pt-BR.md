<p align="center">
  <img src="assets/logo.svg" alt="Logo do Dummy User Manager: um pato de gravata, com o nome do projeto e as tecnologias que ele usa" width="640">
</p>

# Dummy User Manager

[English](README.md) · **Português (Brasil)** · [Español (Latinoamérica)](README.es-419.md)

> Uma API pequena de gerenciamento de usuários, construída com exagero de propósito: FastAPI, PostgreSQL, Helm e Terraform, em Python 3.13+.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 19](https://img.shields.io/badge/PostgreSQL-19-336791.svg)](https://www.postgresql.org/)
[![Chart Helm](https://img.shields.io/badge/Helm-chart-0F1689?logo=helm&logoColor=white)](#rodando-no-kubernetes)
[![Terraform](https://img.shields.io/badge/Terraform-kind-844FBA?logo=terraform&logoColor=white)](#infraestrutura-como-código)
[![Servidor MCP](https://img.shields.io/badge/MCP-server-555555)](#servidor-mcp)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## O que é isto?

O Dummy User Manager é uma API de gerenciamento de usuários com quatro tabelas e vinte e um endpoints,
cercada de tudo o que se espera de um serviço em produção: access tokens JWT, refresh tokens
rotativos e tokens pessoais, papéis de admin e de usuário, um bloqueio de login que não revela quais contas existem,
uma checagem de senhas vazadas, PostgreSQL com migrations do Alembic, um chart Helm com hardening,
Terraform para um cluster local, NetworkPolicies testadas em vez de presumidas e um servidor
MCP. É muito mais do que algumas dezenas de usuários precisam: é
[exagero de propósito](#por-que-isto-é-exagero-de-propósito).

O código em si continua pequeno e fácil de ler. As rotas chamam os serviços, os serviços chamam os
repositórios e os repositórios rodam SQL parametrizado no PostgreSQL. Sem ORM, sem abstração
escondida.

Uma segunda versão da API, em Go e com o mesmo comportamento, está em [`go/`](go). Quem instala escolhe uma, com o
[Docker](#como-escolher) ou no [Kubernetes](#as-escolhas-no-kubernetes).

Ele também é um template do GitHub: a seção [Usando este template](#usando-este-template) lista o
que mudar num repositório criado a partir dele.

> Escolhi um domínio simples de propósito, para que as decisões de engenharia fiquem fáceis de examinar. O objetivo do projeto não é a complexidade do negócio, e sim mostrar uma implementação limpa, um design moderno de API em Python, contêineres, testes e prontidão para deploy.

### Sumário

- [Funcionalidades](#funcionalidades) · [Tecnologias](#tecnologias) · [Estrutura do projeto](#estrutura-do-projeto)
- [Primeiros passos](#primeiros-passos): localmente, com Docker, mudando para o outro banco, no Kubernetes, atualizando
- [Usando este template](#usando-este-template)
- [Referência da API](#referência-da-api) · [Modelo de dados](#modelo-de-dados) · [Configuração](#configuração)
- [Qualidade de código](#qualidade-de-código) · [Arquitetura](#arquitetura) · [Scripts de linha de comando](#scripts-de-linha-de-comando)
- [Servidor MCP](#servidor-mcp) · [Infraestrutura como código](#infraestrutura-como-código)
- [Por que isto é exagero (de propósito)](#por-que-isto-é-exagero-de-propósito) · [Segurança](#segurança) ·
  [QA](#qa-1)

---

## Funcionalidades

- **Ciclo CRUD completo**: criar, consultar, atualizar, inativar, reativar, desbloquear e excluir usuários
- **OAuth2 + JWT**: fluxo de senha em `/auth/token` (funciona com o botão **Authorize** do Swagger), access tokens de vida curta, refresh tokens rotativos com detecção de reuso, e logout
- **Tokens pessoais**: no estilo do GitHub, para programas: mostrados uma única vez, com escopo (`read` ou `read:write`) e prazo de validade, e inúteis para criar outros tokens ou definir uma senha
- **Convites**: crie um usuário sem senha e deixe que ele mesmo a defina, com um convite de uso único que só um admin com login consegue ver
- **Papéis**: o `admin` gerencia todos os usuários; o `user` só consulta e edita o próprio perfil e troca a própria senha; o último admin que consegue entrar não pode ser removido nem bloqueado
- **Bloqueio por tentativas**: conta as tentativas de login que falharam e bloqueia o usuário depois de N falhas seguidas, com o mesmo `401` para um e-mail desconhecido, então não dá para descobrir quais contas existem
- **Checagem de senhas vazadas**: toda senha nova é consultada no Pwned Passwords do Have I Been Pwned com k-anonimato (só 5 caracteres do SHA-1 saem) e recusada quando aparece em um vazamento
- **Reativação e desbloqueio**: endpoints próprios para recuperar usuários inativados por um administrador ou bloqueados no login
- **Paginação e filtros**: listagem com limit/offset e filtros opcionais por nome, e-mail e status
- **Validação de entrada e tratamento de erros**: 400, 401, 403, 404, 409 e 422, todos cobertos
- **Cabeçalhos de segurança**: `nosniff`, `X-Frame-Options`, `Referrer-Policy`, uma CSP restrita no JSON e `no-store` em `/auth` e `/users`
- **Logs estruturados**: loguru com rotação de arquivos por data e hora e nível configurável por variável de ambiente
- **Swagger UI**: documentação interativa da API em `/docs`, sem configuração extra
- **Docker, do seu jeito**: o Compose sobe a API em Python ou em Go, no PostgreSQL ou no MySQL, em um contêiner ou já rodando em outro lugar, com um comando; três imagens, nenhuma roda como root, com as imagens-base fixadas por digest; e um script que muda tudo para o outro banco
- **PostgreSQL com migrations**: pool de conexões, SQL direto e parametrizado, chave estrangeira com cascata, row locks onde duas requisições disputam a mesma linha, e migrations com Alembic (`uv run migrate`)
- **Chart Helm**: qualquer uma das APIs em qualquer um dos bancos, no cluster ou fora dele (URL e CA vindos de Secrets, certificado verificado), com o servidor MCP se você quiser; duas réplicas sob o Pod Security `restricted` que rodam as migrations num init container, PodDisruptionBudget e NetworkPolicies, em IPv4 e IPv6; publicado no GHCR como chart OCI a cada release
- **Terraform e uma rede testada**: um cluster kind descartável em `infra/local/` e um script que prova que as NetworkPolicies bloqueiam o que devem, para cada API, banco e lugar
- **Configurações do GitHub como código**: as configurações do repositório, os recursos de segurança e o ruleset que protege a `main` ficam em `infra/github/`, importados do que o GitHub já tem e aplicados só pelo mantenedor
- **Testes**: pytest contra um PostgreSQL de verdade (testcontainers), propriedades com Hypothesis, disputas checadas com row locks de verdade, um mínimo de 97% de cobertura de branches e uma suíte de QA com Playwright para as releases
- **CI/CD**: pipeline no GitHub Actions no Python 3.13 e no Python da imagem, com lint, formatação, ortografia, checagem de tipos, testes, lint e validação de schema do Helm, checagens do Terraform, revisão gramatical da documentação e as três imagens geradas, testadas e enviadas para o GHCR (o SHA do commit a partir da `main`; a versão a partir das tags `v*`; nunca `latest`)
- **Hooks de pre-commit**: codespell, ruff, pyright e checagens básicas dos arquivos
- **Documentação trilíngue**: em inglês, em português do Brasil e em espanhol latino-americano, revisada com o LanguageTool e com um script que compara a estrutura e os links
- **Scripts de linha de comando**: `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean`, `uv run migrate-db` e `uv run migrate-from-duckdb`, registrados como entry points do projeto
- **Servidor MCP**: um [servidor MCP](#servidor-mcp) opcional, para o Claude consultar usuários pela API e, com um token que permita, alterá-los depois da sua confirmação

---

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.13+ |
| Gerenciador de pacotes | [uv](https://github.com/astral-sh/uv) |
| Framework web | FastAPI |
| Banco de dados | PostgreSQL 19 (psycopg 3 e o pool de conexões dele) ou MySQL 9.7 LTS (PyMySQL, com o pool do SQLAlchemy) |
| Migrations | Alembic |
| Validação | Pydantic v2 |
| Hash de senhas | bcrypt |
| Tokens | PyJWT (HS256) |
| Logs | loguru |
| Testes | pytest + testcontainers, Hypothesis, Playwright (QA) |
| Lint | ruff |
| Checagem de tipos | pyright |
| Contêineres | Docker + Kubernetes (Helm) |
| Infraestrutura como código | Terraform + kind, Terraform + o provider do GitHub |
| Integração com IA | Servidor MCP (o SDK `mcp`, opcional) |

---

## Estrutura do projeto

O [mapa do projeto](docs/TREE.pt-BR.md) tem todos os arquivos, com a função de cada um, e um caminho curto para começar a ler o código.

```
src/
  dummy_user_manager/
    main.py                  # app FastAPI, lifespan (checa a config, abre o pool, cria o primeiro admin)
    api/
      dependencies.py        # banco, serviços, usuário atual e guarda de admin
      middleware.py          # cabeçalhos de segurança, tamanho do corpo, erros inesperados
      docs.py                # Swagger UI e ReDoc, de pages/
      responses.py           # as respostas de erro que cada rota declara no OpenAPI
      routes/
        users.py             # handlers HTTP de /users
        auth.py              # handlers HTTP de /auth
        personal_tokens.py   # handlers HTTP de /users/me/tokens
        invites.py           # handlers HTTP para criar e aceitar convites
    schemas/
      user.py                # modelos Pydantic de requisição e resposta
      personal_token.py      # tokens pessoais, seus escopos e seu formato
      invite.py              # convites e seu formato
      common.py              # respostas de saúde e de erro
    services/
      user_service.py        # regras de usuário: hash, bloqueio, papéis, último admin
      token_service.py       # access tokens JWT, rotação e revogação dos refresh tokens
      personal_token_service.py   # tokens pessoais: limite, último uso e revogação
      invite_service.py      # convites: validade e uso único
      auth_service.py        # login, refresh, logout e usuário atual
    clients/
      pwned_passwords.py     # API de faixas do Pwned Passwords (checagem de senhas vazadas)
    repositories/
      user_repository.py     # SQL na tabela users
      token_repository.py    # SQL na tabela refresh_tokens (rotação sob row lock)
      personal_token_repository.py   # SQL na tabela personal_access_tokens
      invite_repository.py   # SQL na tabela user_invites
    db/
      connection.py          # pool de conexões, conexões dos scripts, espera pelo banco
      copy.py                # copia todas as linhas para um banco do outro tipo
      database.py            # empresta uma conexão por unidade de trabalho e a repete após um deadlock
      engines/               # o que PostgreSQL e MySQL fazem diferente, um módulo para cada
      mysql_ddl.py           # funções de apoio para o lado MySQL das migrations
      migrate.py             # roda as migrations do Alembic
      migrations/            # env.py e versions/ do Alembic (o schema)
    core/
      config.py              # todas as configurações, lidas do ambiente e validadas na subida
      exceptions.py          # exceções de domínio
    utils/
      setup_logger.py        # configuração do loguru
    _scripts/
      serve.py               # entry point do Uvicorn (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # cria 26 usuários fictícios (A-Z)
      create_admin.py        # cria um admin (uv run create-admin)
      clean.py               # limpa caches e logs
      migrate_db.py          # do PostgreSQL para o MySQL e de volta (uv run migrate-db)
      migrate_from_duckdb.py # cópia única de um arquivo DuckDB da 2.x (uv run migrate-from-duckdb)
      mcp_server.py          # entry point do servidor MCP (uv run --extra mcp mcp-server)
      mcp_server_http.py     # o mesmo, como serviço (uv run --extra mcp mcp-server-http)
    mcp_server/
      config.py              # configurações DUM_API_* e DUM_MCP_*
      api_client.py          # cliente HTTP da API: token e erros
      server.py              # o servidor e as tools somente leitura
      http_service.py        # o serviço HTTP: token de cada cliente, checagens e limites
      write_tools.py         # as tools que alteram usuários
      confirmation.py        # a pergunta que uma pessoa responde antes de uma alteração
      tool_calls.py          # como uma tool chama a API: log, erros, schemas
tests/
  conftest.py
  tls.py                     # uma CA de teste e bancos que só aceitam TLS
  test_schemas.py
  test_repository.py
  test_service.py
  test_service_roles.py
  test_tokens.py
  test_personal_tokens.py    # tokens pessoais, e cada escopo em todas as rotas
  test_invites.py            # usuários sem senha, convites e suas disputas
  test_api.py
  test_errors.py             # corpo do 422 e do 500, readiness, respostas no OpenAPI
  test_concurrency.py        # requisições que disputam, e nenhuma conexão presa durante o hash
  test_middleware.py
  test_breached_passwords.py
  test_mcp_server.py
  test_mcp_write_tools.py    # as tools MCP que alteram usuários, e a confirmação
  test_mcp_http.py           # o serviço MCP: cada cliente isolado, checagens e limites
  test_config.py             # configurações e o logger
  test_scripts.py            # os entry points de linha de comando
  test_properties.py         # propriedades dos validadores com Hypothesis
  test_database.py           # DATABASE_URL e o lifespan num pool de verdade
  test_engines.py            # o que pede código próprio em cada banco, os deadlocks e o TLS
  test_migrations.py         # ida e volta do Alembic, o schema e os comentários dele
  test_data_dictionary.py    # o modelo de dados do README, comparado com o banco real
  test_migrate_db.py         # a cópia entre os dois bancos, nos dois sentidos
  test_migrate_from_duckdb.py
  test_compose.py            # o que o Compose sobe para cada escolha no .env
  test_switch_database.py    # o scripts/switch_database.sh, com cada passo falhando
  test_chart.py              # o que o chart Helm renderiza para cada escolha
  test_pins.py               # imagens dos bancos e uv fixados igual em todo lugar, e a versão do chart
qa/
  conftest.py                # banco descartável, migrate e depois a API; grava o relatório
  report.py                  # monta o relatório de QA (HTML e PNG)
  test_api_qa.py             # checagens de ponta a ponta por HTTP
  test_swagger_qa.py         # fluxo do Authorize do Swagger UI num navegador
  test_tls_qa.py             # com --tls: um certificado errado impede a API de subir
  test_image_qa.py           # com --image: as três imagens, e o servidor MCP na dele
  test_both_qa.py            # com --api both: as APIs em Python e em Go no mesmo banco
docker/
  Dockerfile                 # a API em Python e as migrations, e o servidor MCP
  go.Dockerfile              # a API em Go
  docker-compose.yml         # a entrada: inclui o que o .env escolhe
  docker-compose.base.yml    # o que toda combinação tem
  docker-compose.api-*.yml   # a API: python ou go
  docker-compose.db-*.yml    # o banco: postgresql, mysql ou external
  examples/                  # um .env para cada combinação
charts/
  dummy-user-manager/        # o chart Helm: a única fonte do Kubernetes
    Chart.yaml
    values.yaml              # todas as configurações, comentadas
    values.schema.json       # valida os values
    templates/               # a API, os bancos, o servidor MCP, a cópia, NetworkPolicies, NOTES
infra/
  local/
    cluster/                 # cluster kind para testar o chart (Terraform)
    app/                     # instala o chart nele, em qualquer combinação (Terraform)
  github/                    # as configurações do repositório e o ruleset da main (Terraform)
scripts/
  switch_database.sh         # muda uma instalação com Compose para o outro banco
  k8s_netpol_check.sh        # testa o chart e as NetworkPolicies dele num cluster kind
  k8s_probe.py               # o que ele roda dentro do cluster
  languagetool.sh            # servidor local do LanguageTool para checar a documentação
  check_text.py              # gramática e ortografia da documentação (en, pt-BR e es-419)
  check_docs.py              # links, âncoras e a mesma estrutura em todos os idiomas
  text_check.toml            # o que a checagem da documentação aceita
alembic.ini                  # para o `uv run alembic revision` durante o desenvolvimento
docs/
  SESSION_PROMPT.md          # prompt para começar uma sessão com um assistente de IA
  switch-database-kubernetes.md  # os passos até o outro banco, com o chart
  eks-rds.md                 # o chart na AWS, com um banco gerenciado
  releases/                  # notas de versão
  qa-v*.png                  # relatórios de QA das releases anteriores
.github/
  workflows/
    ci.yml                   # lint, testes, Helm, Terraform, docs; publica as imagens e o chart
    netpol.yml               # a checagem da network policy, sob demanda
  dependabot.yml             # atualizações semanais das dependências
  FUNDING.yml                # o GitHub Sponsors do mantenedor
```

---

## Primeiros passos

### Pré-requisitos

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker, para o PostgreSQL (ou qualquer PostgreSQL 19 que você consiga acessar) e para os testes

### Rodando localmente

```bash
# Clone e instale
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Configure: copie o exemplo e defina o JWT_SECRET_KEY e o POSTGRES_PASSWORD (o DATABASE_URL é
# montado a partir dele)
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
uv run python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

# Suba o PostgreSQL (o service do compose, em 127.0.0.1:5432)
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres

# Crie o schema (Alembic); rode de novo a cada atualização
uv run --env-file .env migrate

# Crie o primeiro admin (pede nome, e-mail e senha)
uv run --env-file .env create-admin

# Suba a API (ela lê o .env sozinha)
uv run serve

# Crie 26 usuários fictícios (opcional)
uv run --env-file .env seed
```

A API fica disponível em `http://localhost:8000`.
A documentação interativa (Swagger UI) fica em `http://localhost:8000/docs`: clique em
**Authorize** e entre com o e-mail do admin (no campo `username`) e a senha.

A API não sobe sem o `DATABASE_URL` definido e um `JWT_SECRET_KEY` de pelo menos 32 caracteres.
Ela não cria o schema: quem cria é o `uv run migrate`. Em vez do
`uv run create-admin`, você pode definir `ADMIN_NAME`, `ADMIN_EMAIL` e `ADMIN_PASSWORD`: o admin é
criado na subida da API quando ainda não existe nenhum.

### Rodando com Docker

Um comando sobe tudo: o banco, as migrations e a API. Você só precisa do Docker (com o Compose 2.24 ou mais
novo). Escolha uma combinação, e a cópia do exemplo dela é o seu `.env`:

| API | Banco | Exemplo |
|---|---|---|
| Python (FastAPI) | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env), o padrão |
| Python (FastAPI) | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) |

```bash
cp docker/examples/python-postgresql.env .env   # ou outro
openssl rand -hex 32                            # para o JWT_SECRET_KEY, no .env
openssl rand -hex 24                            # para a senha do banco, no .env
# No .env, preencha também ADMIN_NAME, ADMIN_EMAIL e ADMIN_PASSWORD: o primeiro admin

docker compose --env-file .env -f docker/docker-compose.yml up --build
```

A API fica em `http://localhost:8000`, e a documentação interativa, em `http://localhost:8000/docs`.

#### Como escolher

| No `.env` | Valores | O que decide |
|---|---|---|
| `DUM_API` | `python` (padrão), `go` | A API. As duas dão as mesmas respostas, com as mesmas tabelas |
| `DUM_DATABASE` | `postgresql` (padrão), `mysql`, `external` | O banco: um contêiner aqui ou um que já roda em outro lugar |
| `COMPOSE_PROFILES` | vazio (padrão), `mcp` | Se o [servidor MCP](#como-rodar-como-serviço) também sobe, como serviço |

- **A API:** a de Python recarrega sozinha quando você muda o código, e é a melhor para ler primeiro. A de Go é para
  uma máquina pequena: cerca de 6 MB de memória em repouso, em vez de 140 MB, e uma imagem de 18 MB, em vez de 480 MB. Para
  passar de uma para a outra, mude o `DUM_API` e rode o mesmo comando de novo: os usuários, as senhas e as
  sessões ficam no banco.
- **O banco:** sem preferência, fique com o PostgreSQL, que usa cerca de 35 MB de memória em repouso, enquanto o MySQL usa
  450 MB. Para mudar depois, com os seus dados, veja
  [Mudando para o outro banco](#mudando-para-o-outro-banco).
- **Um banco externo:** defina `DUM_DATABASE=external` e a URL completa dele em `DATABASE_URL`, que já diz se é
  PostgreSQL ou MySQL. Em um contêiner, `127.0.0.1` é o próprio contêiner, e não a sua máquina.
  Para conferir o certificado do servidor, defina `PGSSLMODE=verify-full` e `PGSSLROOTCERT` no PostgreSQL, ou `MYSQL_SSL_CA`
  no MySQL, com o caminho absoluto da CA na sua máquina: o Compose monta o arquivo.
- **Os dados** ficam em um volume, `pgdata` ou `mysqldata`: o `down` mantém o volume, e o `down -v` apaga.
- **O `--env-file .env` é necessário:** sem ele, o Compose procuraria o `docker/.env`, e as senhas estão escritas
  só no `.env`.

### Rodando no MySQL

A API também roda no MySQL 9.7 LTS, com o mesmo comportamento: o esquema da `DATABASE_URL` escolhe o
banco, e nada mais muda. Com Docker, veja [Rodando com Docker](#rodando-com-docker). A partir do código, só
estes passos são diferentes. O MariaDB não é suportado.

```bash
# No .env, defina DUM_DATABASE=mysql e a MYSQL_PASSWORD, e troque a linha do DATABASE_URL por esta,
# depois da senha
# DATABASE_URL=mysql://dum:${MYSQL_PASSWORD}@127.0.0.1:3306/dummy_user_manager

# Suba o MySQL (o service do compose, em 127.0.0.1:3306); a primeira inicialização leva alguns segundos
docker compose --env-file .env -f docker/docker-compose.yml up -d mysql

# Depois, igual ao PostgreSQL
uv run --env-file .env migrate
uv run --env-file .env create-admin
uv run serve
```

- **TLS:** aponte `MYSQL_SSL_CA` para o arquivo com o certificado da CA do servidor, e o certificado e o
  nome do servidor passam a ser conferidos. Sem ela, a conexão continua criptografada, mas quem responder
  é aceito. Um servidor sem TLS é recusado (o MySQL já vem com TLS ligado). A URL não aceita opções.
- **Migrations:** o MySQL não desfaz uma mudança de schema. Se o `migrate` parar no meio, rode de novo:
  ele termina o que faltou. Nos dois bancos, ele espera no máximo 10 segundos por uma tabela que outra
  transação está usando, porque a API espera atrás dele. Depois disso, para com um erro: encerre essa transação, que
  costuma ser uma que alguém deixou aberta em um cliente de banco, ou um backup, e rode de novo.
- **Vindo do DuckDB:** o `migrate-from-duckdb` só grava no PostgreSQL. Para seguir até o MySQL, veja a
  próxima seção.

### Mudando para o outro banco

O `migrate-db` copia todos os dados do PostgreSQL para o MySQL, ou do MySQL para o PostgreSQL: usuários,
refresh tokens, tokens pessoais e convites, com os mesmos IDs, hashes de senha, estados e datas. Ninguém
precisa fazer login de novo nem pedir outro token, desde que a `JWT_SECRET_KEY` continue a mesma.

#### Com o Docker Compose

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
  como em [Como escolher](#como-escolher).
- **Para voltar mais tarde:** o banco antigo ainda tem os dados antigos, e as linhas nunca são misturadas. Por isso o script
  recusa a mudança e mostra o comando que apaga esse banco.
- **Quanto tempo leva:** com poucos usuários, cerca de 10 segundos sem a API. A cópia em si levou de 22 a 40 segundos com
  100.000 usuários e 360.000 tokens e convites.

#### Na mão

1. Pare a API, com todas as réplicas. O que ela gravar depois do início da cópia fica para trás.
2. No `.env`, renomeie a linha do `DATABASE_URL` para `SOURCE_DATABASE_URL` e escreva um novo `DATABASE_URL`,
   com o banco novo e vazio. Se a linha antiga nunca foi alterada, ela usa a `POSTGRES_PASSWORD`: mantenha essa também.
3. Crie o schema, confira e copie:

   ```bash
   uv run --env-file .env migrate              # o schema, no banco novo
   uv run --env-file .env migrate-db --check   # todas as checagens, sem gravar nada
   uv run --env-file .env migrate-db           # a cópia
   ```

4. Suba a API, veja se está tudo funcionando e tire o `SOURCE_DATABASE_URL` do `.env`: ele ainda tem a senha do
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

### Rodando no Kubernetes

O chart Helm em `charts/dummy-user-manager` instala qualquer combinação, com as mesmas escolhas do Docker
Compose. Cada value vem comentado no `values.yaml` dele, e um erro de digitação, um tipo errado ou duas
escolhas que não combinam param a instalação com uma mensagem. Precisa do Helm 3.14 e do Kubernetes 1.29, ou mais novos.

```bash
# O namespace, com os labels que exigem o perfil "restricted" do Pod Security (o chart não é dono
# do namespace)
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
grep ADMIN_PASSWORD api.env   # guarde: é com ela que você faz login
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

# A partir do chart que cada release publica no GHCR (ele já aponta para as imagens daquele repo)
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <versão> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Abra http://127.0.0.1:8000/docs e faça login
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

Essa é a API em Python no PostgreSQL, dentro do cluster. Para instalar a partir deste repo em vez do GHCR,
use a pasta `charts/dummy-user-manager` e acrescente `--set image.repository=ghcr.io/<owner>/<repo>`: ele
não tem valor padrão, então um projeto criado a partir do template nunca baixa a imagem de outra pessoa.

#### As escolhas no Kubernetes

Acrescente à instalação, ou a um upgrade depois:

| Value | No Compose | Valores |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (padrão), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (padrão), `mysql`. Para um banco externo, o que o URL dele diz |
| `database.mode` | `DUM_DATABASE=external` | `local` (padrão), no cluster; `external`, um que já roda em outro lugar |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (padrão), `true`: roda também o [servidor MCP](#como-rodar-como-serviço) |
| `auth.existingSecret` | `JWT_SECRET_KEY` e `ADMIN_*` | O Secret criado acima. Vazio: o chart gera a chave |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | Um Secret com a senha. Vazio: o chart gera |
| `externalDatabase.existingSecret` | `DATABASE_URL` | Um Secret com o URL inteiro |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | Um Secret com a CA do servidor |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | Os nomes públicos do servidor MCP |
| `config` | as variáveis de mesmo nome | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` e as outras de [Configuração](#configuração) |

Por exemplo, a API em Go no MySQL, com o servidor MCP:

```bash
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <versão> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set api.implementation=go --set database.engine=mysql --set mcp.enabled=true
```

- **Para trocar uma delas depois**, faça um upgrade com ela, e o resto fica como estava. De uma API para a
  outra, nenhuma requisição se perde:

  ```bash
  helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
    --version <versão> --namespace dummy-user-manager --wait \
    --reset-then-reuse-values --set api.implementation=go
  ```

  O outro banco começa vazio, então o chart se recusa a ir para ele sem os dados:
  [Mudar para o outro banco no Kubernetes](docs/switch-database-kubernetes.pt-BR.md) tem os passos.
- **As imagens** são a `image.repository`, a mesma com `-go` e a mesma com `-mcp`, e a tag é o `appVersion` do
  chart. `image`, `api.goImage` e `mcp.image` trocam cada uma, ou a fixam pelo digest. O chart
  recusa a `latest`.
- **Cada pod roda as migrations antes**, num init container que é sempre a imagem Python, e as duas réplicas são trocadas
  uma de cada vez. Um PodDisruptionBudget mantém uma de pé durante o drain de um nó. Se um pod ficar em `Init:Error`, o motivo
  está em `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **O primeiro admin**, quando ele não estava no Secret: as notas que a instalação mostra dizem como criar.
  Depois que ele existir, tire as chaves `ADMIN_*` do Secret.
- **O servidor MCP** fica no Service `dummy-user-manager-mcp`, porta 80, caminho `/mcp`. Para quem está fora, coloque na frente um
  ingress com `https`, que mantenha o cabeçalho `Host`, e o nome dele em `mcp.allowedHosts`.
- **Uma service account:** os pods usam a padrão do namespace, sem o token dela. Com `serviceAccount.create=true`
  o chart cria uma para eles, e com `serviceAccount.name` ele usa a sua.
- **IPv4, IPv6 ou os dois:** os mesmos values funcionam em qualquer cluster.

#### Banco no cluster (`database.mode=local`, o padrão)

O chart roda o PostgreSQL ou o MySQL como um StatefulSet de uma réplica, com a imagem oficial (fixada por tag
e digest), um PersistentVolumeClaim de 1Gi na StorageClass padrão do cluster
(`postgresql.persistence` ou `mysql.persistence`), um headless Service e a própria NetworkPolicy. Num cluster sem
StorageClass padrão, o claim fica em `Pending`. O claim sobrevive ao `helm uninstall`; apagar o
namespace apaga o claim, e os dados junto.

Os segredos que você não informar são gerados na primeira instalação e lidos de volta com
`lookup` a cada upgrade, então nunca mudam. O Secret do banco também fica no uninstall, já que
o volume de dados foi inicializado com aquela senha. **O `lookup` não funciona com
`helm template` nem com o Argo CD**, que renderizam sem cluster: lá, cada renderização geraria
segredos novos. Crie todos você mesmo e passe os nomes:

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

A senha entra no `DATABASE_URL` sem codificação, então use só letras e dígitos. Uma instância,
sem réplicas, sem failover, sem backups: serve para uma demo. Para PostgreSQL no cluster em
produção, rode um operator como o [CloudNativePG](https://cloudnative-pg.io/) (réplicas,
failover, backups, TLS) e conecte nele com `database.mode=external`; o chart não o instala para
você.

#### Banco externo (`database.mode=external`)

Para um PostgreSQL ou MySQL gerenciado, um operator ou qualquer banco fora do chart. Nenhum banco é
renderizado; o URL vem de um Secret (nunca dos values), e o chart falha logo se ele faltar. Na AWS,
siga [EKS e RDS](docs/eks-rds.pt-BR.md).

```bash
# O URL inteiro, num arquivo com esta única linha:
#   database-url=postgresql://dum:<senha>@db.example.com:5432/dummy_user_manager
# ou, para o MySQL:
#   database-url=mysql://dum:<senha>@db.example.com:3306/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# A CA que assinou o certificado do servidor
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <versão> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **TLS:** com o `externalDatabase.tls.existingSecret`, a CA é montada somente leitura, e o certificado e o nome do
  servidor são verificados, pela API e pelas migrations (`PGSSLMODE=verify-full` e
  `PGSSLROOTCERT`, ou `MYSQL_SSL_CA`). Não coloque `sslmode` num URL do PostgreSQL, onde ele teria precedência; um
  URL do MySQL não aceita opções. Sem CA, nada prova que o servidor é o certo: serve para um
  teste, mas não para produção.
- **Rede:** a NetworkPolicy da API libera a porta do banco, 5432 ou 3306 (`externalDatabase.port` para
  outra), só para os `externalDatabase.cidrs`, obrigatórios enquanto `networkPolicy.enabled` estiver ligado. Uma NetworkPolicy filtra por IP,
  nunca por nome de host: para um banco gerenciado cujo endereço pode mudar, informe as sub-redes dele, ou use um
  plugin de rede com políticas por FQDN (veja [Segurança](#segurança)).

#### Atualizando a partir dos manifests puros (`k8s/`)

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
# deslogado). O chart monta o DATABASE_URL sozinho; o do Secret antigo é sobrescrito.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

A API fica fora do ar entre o delete e o rollout. O namespace mantém os labels dele; se os do
Pod Security ainda não estiverem lá, adicione-os (veja
[Rodando no Kubernetes](#rodando-no-kubernetes)).

Quem vem direto da 2.0.0 ainda não tem o Secret do PostgreSQL: deixe de fora as duas linhas
`postgresql.auth`, e o chart gera a senha. Antes disso, copie o arquivo do DuckDB para fora (próxima
seção).

### Atualizando a partir da 3.x com Docker

Nada muda no `.env`: sem nenhuma das variáveis novas, continua a API em Python no PostgreSQL, com o mesmo
volume. Baixe o código novo e rode o mesmo comando:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Os usuários, as senhas e as sessões continuam como estavam. A API fica parada por cerca de 10 segundos. Depois disso, você
pode escolher a API em Go ou o MySQL, como em [Como escolher](#como-escolher).

- **Se o `migrate` parar** porque uma tabela está em uso, encerre a transação que alguém deixou aberta no banco e rode
  o comando de novo. Nada foi alterado.
- **O que é novo para quem chama a API:** um corpo com mais de 16 KiB é recusado com um 413, e cabeçalhos com mais de uns
  16 KiB, com um 400. Cada requisição não gera mais uma linha no log.
- **O servidor MCP** não faz mais login com e-mail e senha: crie um [token pessoal](#tokens-pessoais) e defina
  `DUM_API_TOKEN` na configuração do host.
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

### Atualizando a partir da 3.x com Helm

Os seus values ficam como estão: sem nenhum dos novos, continua a API em Python no PostgreSQL. Precisa do Helm
3.14 ou mais novo:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <versão> --namespace dummy-user-manager --reset-then-reuse-values --wait
```

Os usuários, as senhas, as sessões, os Secrets gerados e o volume do PostgreSQL continuam como estavam. Depois
disso, você pode escolher a API em Go, o MySQL ou o servidor MCP, como em
[As escolhas no Kubernetes](#as-escolhas-no-kubernetes).

- **Quanto demora:** cerca de 35 segundos num cluster de teste. Com o PostgreSQL no cluster, o pod dele reinicia uma vez, e por
  uns 7 desses segundos ninguém faz login nem é consultado. Fora isso, os pods da 3.x recusam algumas requisições enquanto saem. Os
  próximos upgrades não têm nenhum dos dois: o banco só reinicia por uma imagem nova dele mesmo.
- **Não use `--reuse-values`:** ele deixa de fora os values que a 3.x não tinha, e o chart para, com um aviso.
- **Se um pod ficar em `Init:Error`**, provavelmente uma tabela está em uso: encerre a transação que alguém deixou aberta no
  banco, e o pod tenta de novo sozinho. O log do contêiner `migrate` dele diz o motivo, e os pods antigos
  continuam atendendo.
- **Até que todos os pods sejam novos**, não crie usuário sem senha: um pod da 3.x não sabe o que é isso.
- **O que é novo para quem chama a API, e para o servidor MCP**, é o mesmo que
  [com Docker](#atualizando-a-partir-da-3x-com-docker).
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

### Atualizando a partir da 2.x

A 3.0.0 troca o DuckDB pelo PostgreSQL. Nada migra sozinho:

1. **Configuração:** o `DB_PATH` saiu; defina o `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). No Kubernetes, o chart Helm o monta (banco
   no cluster) ou o lê de um Secret (banco externo): veja
   [Rodando no Kubernetes](#rodando-no-kubernetes).
2. **Schema:** a API não cria mais as tabelas na subida. Rode o `uv run migrate` (Alembic) antes de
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
5. **Tags da imagem:** o CI não publica mais a `latest`; fixe uma versão (`:3.0.0`).
6. **Kubernetes:** os manifests do `k8s/` viraram um chart Helm; veja
   [Atualizando a partir dos manifests puros](#atualizando-a-partir-dos-manifests-puros-k8s).

---

## Usando este template

Este repositório é um template do GitHub: o **Use this template** cria um repositório novo com os
arquivos dele e nada do histórico. O código não cita nenhum dono: o CI publica as imagens em
`ghcr.io/<owner>/<repo>` (Python), `-go` e `-mcp`, e o chart em `oci://ghcr.io/<owner>/charts`, ambos tirados do repositório
onde ele roda, e o chart Helm não tem imagem padrão. Mas alguns arquivos citam o mantenedor. No
seu repositório novo:

- [ ] **Patrocínio:** o `.github/FUNDING.yml` aponta para o GitHub Sponsors do mantenedor. Coloque
  a sua conta nele ou apague o arquivo, e faça o mesmo com a seção [Apoie](#apoie).
- [ ] **Links:** o badge do CI e o URL do `git clone` apontam para este repositório nos três idiomas
  (`README.md`, `README.pt-BR.md` e `README.es-419.md`); troque pelos do seu.
- [ ] **Licença e contato de segurança:** troque a linha de copyright do `LICENSE`. O `SECURITY.md`
  e as duas traduções dele pedem um relato privado ao dono do repositório: ative o private
  vulnerability reporting nas configurações de segurança do repositório, ou escreva um contato ali.
- [ ] **Segredos:** gere o seu próprio `JWT_SECRET_KEY` para cada ambiente (pelo menos 32
  caracteres), nunca um tirado de exemplo:

  ```bash
  uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- [ ] **`User-Agent` do Pwned Passwords:** não há nada para configurar. A checagem de senhas vazadas
  envia o nome e a versão do pacote instalado (`dummy-user-manager/<version>`). Para ela citar o
  seu projeto, renomeie a distribuição (o `name` do `pyproject.toml`) e também o pacote
  `src/dummy_user_manager`, já que o nome é buscado pelo pacote, e depois rode `uv lock`; ou mude
  o `default_user_agent()` em `clients/pwned_passwords.py`.
- [ ] **Publicação no GHCR:** deixe o GitHub Actions ativado. Os jobs que publicam pedem o
  `packages: write` por conta própria, então a permissão padrão do token, só de leitura, basta;
  numa organização, a política dela precisa deixar o Actions publicar pacotes. O primeiro push cria
  as imagens e o chart como pacotes privados: deixe-os públicos nas configurações de cada pacote, ou
  dê ao cluster um pull secret (`imagePullSecrets` nos values do chart).
- [ ] **Repositório da imagem:** ao instalar o chart a partir da sua cópia, defina o
  `image.repository` com a sua imagem (`ghcr.io/<owner>/<repo>`); sem ele, o chart se recusa a
  renderizar. O chart que o CI publica já vem com ele definido. O Docker Compose gera e nomeia
  uma imagem local, então não precisa de mudança.
- [ ] **Versões:** a versão fica no `pyproject.toml`, na aplicação FastAPI do `main.py` e no `version` e
  no `appVersion` do `charts/dummy-user-manager/Chart.yaml`. Redefina todas juntas se quiser começar a
  sua própria numeração (e rode `uv lock`): a tag da release (`vX.Y.Z`) precisa bater com o chart,
  senão o CI se recusa a publicá-la.
- [ ] **Configurações do GitHub:** o `infra/github/terraform.tfvars` tem o dono, o nome, a
  descrição, a homepage e os topics deste repositório, e `is_template = true`; coloque os seus, e
  apague a linha do `main_ruleset_id`, exceto se a sua branch padrão já tiver um ruleset (aí
  coloque o id dele). Olhe o `main.tf` também: ele espelha este repositório (público, com wiki,
  discussions e todos os métodos de merge ligados). Rode `terraform plan`, revise e só depois rode
  `terraform apply` (veja [Configurações do GitHub](#configurações-do-github-infragithub)). Não vai
  usar? Apague o `infra/github/` e as linhas dele no `ci.yml` e no `dependabot.yml`.
- [ ] **Dependabot:** o `.github/dependabot.yml` abre atualizações semanais agrupadas para o uv, o
  GitHub Actions, as imagens Docker, o chart Helm e os providers do Terraform; mantenha, mude a
  frequência ou tire o que você não usa. Nenhum arquivo `CODEOWNERS` vem junto; crie um se quiser
  revisores obrigatórios.
- [ ] **Histórico:** o `docs/releases/` e os relatórios `docs/qa-v*.png` são das releases deste
  projeto. Mantenha-os como exemplo, ou apague-os e também a seção [QA](#qa-1).

---

## Referência da API

| Método | Endpoint | Acesso | Descrição |
|--------|----------|--------|-----------|
| `GET` | `/health` | público | Liveness: o processo está no ar (sem consultar o banco) |
| `GET` | `/health/ready` | público | Readiness: o banco responde a uma consulta em até 2 segundos; senão, `503` |
| `POST` | `/auth/token` | público | Faz login (formulário de senha do OAuth2) e devolve um par de tokens |
| `POST` | `/auth/refresh` | refresh token | Troca um refresh token por um par novo |
| `POST` | `/auth/logout` | refresh token | Revoga um refresh token |
| `POST` | `/auth/accept-invite` | convite | Define uma senha com um convite |
| `GET` | `/users/me` | qualquer usuário | Consulta o próprio perfil |
| `PUT` | `/users/me` | qualquer usuário | Atualiza o próprio nome e e-mail |
| `PUT` | `/users/me/password` | qualquer usuário, com login | Troca a própria senha |
| `GET` | `/users/me/tokens` | qualquer usuário, com login | Lista os próprios tokens pessoais |
| `POST` | `/users/me/tokens` | qualquer usuário, com login | Cria um token pessoal, mostrado só desta vez |
| `DELETE` | `/users/me/tokens/{token_id}` | qualquer usuário, com login | Revoga um token pessoal |
| `GET` | `/users` | admin | Lista usuários (paginação e filtros) |
| `GET` | `/users/{user_id}` | admin | Busca um usuário pelo ID |
| `POST` | `/users` | admin | Cria um usuário (com papel, com ou sem senha) |
| `POST` | `/users/{user_id}/invite` | admin, com login | Cria um convite para um usuário sem senha, mostrado só desta vez |
| `PUT` | `/users/{user_id}` | admin | Atualiza um usuário, inclusive papel e senha |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inativa um usuário |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reativa um usuário |
| `PATCH` | `/users/{user_id}/unblock` | admin | Desbloqueia um usuário |
| `DELETE` | `/users/{user_id}` | admin | Exclui um usuário |

Não existe cadastro público: só um admin cria usuários. "Com login" quer dizer que a rota recusa um
[token pessoal](#tokens-pessoais).

### Autenticação

O login usa o fluxo de senha do OAuth2: um formulário com o e-mail no campo `username`.

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin@example.com" -d "password=Admin@1234"
```

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "kq3L...",
  "token_type": "bearer",
  "expires_in": 900
}
```

Mande o access token em toda rota protegida:

```bash
curl http://localhost:8000/users/me -H "Authorization: Bearer $ACCESS_TOKEN"
```

Quando ele expirar (`ACCESS_TOKEN_EXPIRE_MINUTES`), troque o refresh token por um par novo. Cada
refresh token vale uma vez só: o par que volta substitui o anterior.

```bash
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" -d "{\"refresh_token\": \"$REFRESH_TOKEN\"}"
```

O logout revoga o refresh token (`POST /auth/logout` com o mesmo corpo, responde `204`). O access
token continua válido até expirar, por isso a vida dele é curta.

- Os refresh tokens são strings aleatórias guardadas só como hash SHA-256 e expiram depois de
  `REFRESH_TOKEN_EXPIRE_DAYS`.
- Reusar um refresh token que já foi trocado revoga todos os refresh tokens daquele usuário: é
  sinal de que o token vazou.
- Trocar a senha, inativar ou excluir um usuário revoga os refresh tokens dele.
- O login apaga do banco os refresh tokens expirados do usuário.
- Toda requisição lê o usuário de novo, então um usuário bloqueado, inativo ou excluído perde o
  acesso na hora, mesmo com um access token válido.
- Uma senha errada recebe o mesmo `401`, seja o e-mail desconhecido, seja o usuário bloqueado ou
  inativo; o `403` de usuário bloqueado ou inativo só vem com a senha certa. Assim, a API não
  revela quais contas existem nem o estado delas.

### Tokens pessoais

Um programa, como o [servidor MCP](#servidor-mcp), não deveria guardar a sua senha. Faça login e crie
um token pessoal para ele:

```bash
curl -X POST http://localhost:8000/users/me/tokens \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "servidor MCP", "scope": "read", "expires_in_days": 90}'
```

A resposta traz o token, que começa com `dum_pat_`. Ele só aparece desta vez: o banco guarda apenas o
hash SHA-256. Mande-o como um access token, em `Authorization: Bearer`.

- O `scope` é `read` (o padrão), que só permite `GET`, ou `read:write`. O que o escopo não permite
  recebe `403`.
- Ele expira depois de `expires_in_days`, de 1 a 365 (padrão 90), e não pode ser renovado. Cada usuário
  tem no máximo 20 que ainda funcionam; um a mais recebe `409`.
- Ele age como o dono, relido do banco em toda requisição. Com o dono bloqueado ou inativo, a
  resposta é `403`, e o token volta a funcionar quando ele é reativado. Trocar a senha não o revoga.
- Ele nunca gerencia tokens, define uma senha nem lê um convite, seja qual for o escopo. Senão, quem
  roubasse um conseguiria um login e continuaria com acesso depois da revogação. Por isso, o token
  `read:write` de um admin só cria usuários [sem senha](#usuários-sem-senha).
- `GET /users/me` mostra o escopo do token usado na chamada, em `token_scope` (`null` depois de um
  login), para um programa saber o que pode fazer.
- `GET /users/me/tokens` lista os seus, com o último uso (com até 5 minutos de atraso). Os expirados
  ficam na lista até você criar outro. `DELETE /users/me/tokens/{token_id}` revoga um na hora.
- Ninguém mais vê ou revoga os seus tokens, nem um admin. Para cortar todos de uma vez, um admin inativa
  o usuário.

### Criar usuário

```http
POST /users
Authorization: Bearer <access token de um admin>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "Secret@123",
  "role": "user"
}
```

O `role` é `admin` ou `user` (padrão `user`).

**Resposta** `201 Created`

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Alice Silva",
  "email": "alice@example.com",
  "role": "user",
  "is_active": true,
  "is_blocked": false,
  "is_pending": false,
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

### Usuários sem senha

Deixe o `password` de fora (ou mande `null`) e o usuário é criado com `is_pending: true`: ninguém sabe
uma senha para ele, então ele não consegue entrar. Ele define a senha com um convite, que um admin pede:

```bash
curl -X POST http://localhost:8000/users/$USER_ID/invite -H "Authorization: Bearer $ACCESS_TOKEN"
```

```json
{
  "invite": "dum_inv_...",
  "expires_at": "2026-03-21T21:00:00Z"
}
```

Entregue o convite à pessoa, que escolhe a senha e depois faz login normalmente:

```bash
curl -X POST http://localhost:8000/auth/accept-invite \
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "Secret@123"}'
```

- Um convite funciona uma vez, por 24 horas. Ele só aparece desta vez: o banco guarda apenas o hash
  SHA-256. Pedir outro substitui o anterior.
- Ele vale tanto quanto uma senha, então um token pessoal não consegue pedir um: o admin faz login. A
  API não manda e-mail. Repasse o convite por um canal de confiança.
- Um convite desconhecido, expirado, usado, substituído ou cancelado recebe sempre o mesmo `400`. Uma
  senha recusada não gasta o convite.
- Quando um admin define a senha (`PUT /users/{user_id}`), o usuário deixa de estar pendente e o convite
  é cancelado. Inativar o usuário também cancela o convite: depois de reativar, peça outro.
- Senhas erradas não bloqueiam um usuário pendente: não há o que adivinhar, e quem soubesse o e-mail
  poderia bloqueá-lo antes mesmo de ele começar.
- Um admin pendente não conta como admin que consegue entrar, então o último que consegue continua
  protegido.

### Listar usuários

```http
GET /users?limit=20&offset=0&name=alice&is_active=true
```

```json
{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "users": [...]
}
```

### Parâmetros de consulta

| Parâmetro | Tipo | Padrão | Descrição |
|-----------|------|--------|-----------|
| `limit` | int | 20 | Quantidade de registros retornados (máximo: 100) |
| `offset` | int | 0 | Quantidade de registros pulados |
| `name` | string | — | Filtra pelo nome (busca parcial) |
| `email` | string | — | Filtra pelo e-mail (busca parcial) |
| `is_active` | bool | — | Filtra pelo status de ativo |

### Regras de validação

| Campo | Regras |
|-------|--------|
| `name` | Só letras e espaços (acentos são aceitos), com pelo menos 2 palavras |
| `email` | Formato válido, convertido para minúsculas e único |
| `password` | De 8 a 32 caracteres e no máximo 72 bytes (uma letra acentuada ocupa 2 bytes, um emoji 4), com pelo menos uma letra maiúscula, uma minúscula, um dígito e um caractere especial; guardada como hash bcrypt |
| `role` | `admin` ou `user` |

**Senhas vazadas.** Sempre que uma senha é definida (`POST /users`, `PUT /users/{user_id}` com
senha, `PUT /users/me/password`, um convite aceito e o primeiro admin), a API a consulta no
[Pwned Passwords do Have I Been Pwned](https://haveibeenpwned.com/Passwords) e a recusa com `422`
quando ela aparece em algum vazamento conhecido. Só os 5 primeiros caracteres hexadecimais do SHA-1
da senha são enviados (k-anonimato, com padding); a comparação acontece na própria API. O login
nunca faz a checagem, então quem teve a senha vazada depois continua conseguindo entrar e trocá-la.
Se a checagem não tiver resposta (erro de rede, timeout, status diferente de 200), a senha é aceita
e um aviso vai para o log. O `BREACHED_PASSWORD_CHECK` desliga a checagem (`off`) ou só registra o
aviso (`warn`). O `uv run seed` grava direto no banco, então nunca passa pela checagem.

### Respostas de erro

| Status | Situação |
|--------|----------|
| `400 Bad Request` | Senha atual errada na troca de senha; o convite não funciona |
| `401 Unauthorized` | E-mail ou senha inválidos; token ausente, inválido, expirado ou revogado |
| `403 Forbidden` | Usuário bloqueado ou inativo (no login, só com a senha certa); rota só para admins; o token pessoal não permite |
| `404 Not Found` | O usuário não existe; você não tem nenhum token pessoal com esse ID |
| `409 Conflict` | E-mail já cadastrado; a ação deixaria o sistema sem nenhum admin que consiga entrar; você já tem 20 tokens pessoais; um convite para quem já tem senha, está bloqueado ou está inativo |
| `422 Unprocessable Entity` | Requisição inválida; a senha nova aparece em um vazamento |
| `503 Service Unavailable` | Só em `/health/ready`: o banco não responde |

O `detail` é uma mensagem, exceto no `422` de uma requisição inválida, em que é uma lista. Cada erro
dela tem só `type`, `loc` e `msg` e nunca repete o que foi enviado, então uma senha recusada não
volta na resposta:

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "password"],
      "msg": "String should have at least 8 characters"
    }
  ]
}
```

---

## Modelo de dados

São quatro tabelas: os usuários, os dois tipos de token e os convites. Quem cria são as migrations em
`src/dummy_user_manager/db/migrations/`; a API nunca cria nem altera uma tabela. O PostgreSQL e o MySQL têm as
mesmas tabelas e colunas, cada um com os seus tipos.

As tabelas e as colunas também têm comentários no próprio banco, em inglês, que dizem o mesmo que o começo de cada
descrição abaixo. Assim, um cliente de banco ou um catálogo de dados já mostra a explicação: `\d+ users` no psql,
`SHOW FULL COLUMNS FROM users` no MySQL. O comentário de uma tabela começa com `dummy-user-manager:`, e é por aí que
as migrations do MySQL reconhecem as tabelas delas.

- **Pode ser vazio** diz se a coluna aceita `NULL` e o que o `NULL` significa ali.
- **Padrão** é o que o banco grava quando nada é enviado, do jeito que o PostgreSQL escreve. Para a hora atual, o MySQL
  usa `CURRENT_TIMESTAMP(6)`.
- **Os IDs** são UUIDs aleatórios, gerados pela API. O MySQL guarda em 16 bytes: use `BIN_TO_UUID(id)` para conseguir ler.
- **Os horários** estão em UTC. O PostgreSQL sabe disso e mostra no fuso horário da sua sessão. Os do MySQL não têm
  fuso: leia como UTC.

### `users`

Uma linha por usuário da API, possa ele fazer login agora ou não. Quem cria é um admin, e também o `create-admin`, as
variáveis `ADMIN_*` e o `seed`. Só um admin exclui, de vez, e os tokens e o convite do usuário vão junto. Inativar
mantém a linha.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | Não | `gen_random_uuid()`, só no PostgreSQL | UUID aleatório do usuário, para o qual as outras tabelas apontam. Chave primária; nunca muda. |
| `name` | `TEXT` | `VARCHAR(255)` | Não | - | Nome completo: pelo menos nome e sobrenome. Letras e espaços, com acentos. Pode repetir. |
| `email` | `TEXT` | `VARCHAR(320)` | Não | - | O que o usuário digita para fazer login, em minúsculas; dois usuários nunca têm o mesmo. O índice em `lower(email)` garante isso, mesmo que outra coisa grave na tabela. |
| `password` | `TEXT` | `VARCHAR(255)` | Não | - | Hash bcrypt, nunca a senha em si. Um usuário pendente também tem um, de um segredo aleatório descartado na hora. |
| `role` | `TEXT` | `VARCHAR(16)` | Não | `'user'` | Um `admin` administra todos os usuários; um `user`, só a própria conta. O banco recusa qualquer outro valor. |
| `is_active` | `BOOLEAN` | `TINYINT(1)` | Não | `true` | Falso quando um admin desativou a conta. Até um admin reativar, o usuário não consegue fazer login nem usar um token. Os refresh tokens dele são cancelados de vez. |
| `is_blocked` | `BOOLEAN` | `TINYINT(1)` | Não | `false` | Verdadeiro depois de senhas erradas demais em sequência, até um admin desbloquear. Enquanto isso, o usuário não consegue fazer login nem usar um token. Nunca acontece com o último admin que consegue fazer login. |
| `failed_login_attempts` | `INTEGER` | `INT` | Não | `0` | Senhas erradas em sequência; volta a 0 em um login ou quando um admin desbloqueia o usuário. Reativar também zera. Ao chegar em `MAX_LOGIN_ATTEMPTS`, o usuário é bloqueado. Nunca é negativo. Não conta enquanto o usuário está bloqueado, inativo ou pendente. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o usuário foi criado; gravado em UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Última mudança no usuário. Um login conta; uma senha errada, só quando bloqueia o usuário. Gravado em UTC. Quem atualiza é a API, não um trigger: uma mudança feita à mão precisa atualizar também. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | Não | `false` | Verdadeiro até o usuário ter uma senha, definida com um convite ou por um admin. Veja [Usuários sem senha](#usuários-sem-senha). |

### `refresh_tokens`

Uma linha por refresh token, que renova um login sem a senha e funciona uma vez só. Cada login cria um, e cada
renovação também. O próximo login do mesmo usuário apaga os que já expiraram. Os access tokens não ficam aqui nem em
nenhuma outra tabela: a API confere a assinatura deles.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do token. O token em si nunca é gravado. Chave primária: um token é sempre procurado pelo hash. |
| `user_id` | `UUID` | `BINARY(16)` | Não | - | Quem fez login; excluir o usuário apaga o token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O token para de funcionar neste momento; gravado em UTC. São `REFRESH_TOKEN_EXPIRE_DAYS` dias depois da criação. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: nem usado, nem cancelado | - | Quando o token foi usado ou cancelado, vazio se nada disso aconteceu; gravado em UTC. Um logout, uma senha nova e uma inativação cancelam o token, e também alguém usar de novo um token antigo. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o token foi criado; gravado em UTC. |

### `personal_access_tokens`

Uma linha por token pessoal, com o qual um programa chama a API em nome do dono. É o dono quem cria. Quando ele cria
outro, os expirados e os revogados dele são apagados. Ninguém tem mais de 20 funcionando.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | Não | `gen_random_uuid()`, só no PostgreSQL | UUID aleatório que identifica o token em listas e logs; não dá acesso a nada. Chave primária. |
| `user_id` | `UUID` | `BINARY(16)` | Não | - | O dono, em nome de quem o token age; excluir o usuário apaga o token. |
| `name` | `TEXT` | `VARCHAR(100)` | Não | - | Nome que o dono escolheu; pode repetir. De 1 a 100 caracteres. |
| `token_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do token. O token em si nunca é gravado. Nunca há dois iguais. |
| `scope` | `TEXT` | `VARCHAR(16)` | Não | - | O que o token pode fazer: `read` só consulta, `read:write` também altera. O banco recusa qualquer outro valor. A API preenche com `read` quando nada é enviado. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O token para de funcionar neste momento; gravado em UTC. De 1 a 365 dias depois da criação, ou 90 se o dono não disser. |
| `last_used_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: nunca usado | - | Último uso, com até 5 minutos de atraso, vazio se nunca foi usado; gravado em UTC. Gravar em toda requisição faria de cada leitura uma escrita. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sim: não cancelado | - | Quando o dono cancelou o token, vazio se não cancelou; gravado em UTC. Trocar a senha não cancela o token. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o token foi criado; gravado em UTC. |

### `user_invites`

No máximo um convite por usuário sem senha, para ele definir a primeira. É um admin quem pede. A linha some quando o
convite é usado, quando outro o substitui, quando um admin define a senha e quando o usuário é inativado ou excluído. Um
convite expirado fica ali até uma dessas coisas acontecer.

| Coluna | PostgreSQL | MySQL | Pode ser vazio | Padrão | O que é |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | Não | - | Para quem é o convite; excluir o usuário apaga o convite. Chave primária, então ninguém tem dois. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | Não | - | SHA-256 do convite. O convite em si nunca é gravado. Nunca há dois iguais. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | - | O convite para de funcionar neste momento; gravado em UTC. São 24 horas depois da criação. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Não | `now()` | Quando o convite foi criado; gravado em UTC. |

### Índices e chaves estrangeiras

O MySQL chama toda chave primária de `PRIMARY`; o resto tem o mesmo nome nos dois.

| Índice | Em | Para quê |
|---|---|---|
| `users_pkey` | `users (id)` | Chave primária. |
| `users_email_key` | `users (lower(email))`, único | Encontra o usuário em um login e recusa um segundo com o mesmo e-mail, com maiúsculas ou não, mesmo que duas requisições cheguem juntas. |
| `users_role_idx` | `users (role)`, só no MySQL | Encontra os admins. Para conferir quem é o último admin, a API trava os admins, e o MySQL trava toda linha por onde passa: sem este índice, seriam todos os usuários. |
| `refresh_tokens_pkey` | `refresh_tokens (token_hash)` | Chave primária. |
| `refresh_tokens_user_id_idx` | `refresh_tokens (user_id)` | Encontra os tokens de um usuário, para cancelar ou apagar. |
| `personal_access_tokens_pkey` | `personal_access_tokens (id)` | Chave primária. |
| `personal_access_tokens_token_hash_key` | `personal_access_tokens (token_hash)`, único | Encontra o token de cada requisição. |
| `personal_access_tokens_user_id_idx` | `personal_access_tokens (user_id)` | Encontra os tokens de um usuário, para listar, contar ou apagar. |
| `user_invites_pkey` | `user_invites (user_id)` | Chave primária. |
| `user_invites_invite_hash_key` | `user_invites (invite_hash)`, único | Encontra o convite que alguém está aceitando. |

| Chave estrangeira | De | Para | Motivo |
|---|---|---|---|
| `refresh_tokens_user_id_fkey` | `refresh_tokens (user_id)` | `users (id)` | Não sobra sessão de um usuário que não existe mais. |
| `personal_access_tokens_user_id_fkey` | `personal_access_tokens (user_id)` | `users (id)` | Nenhum programa continua agindo em nome de um usuário que não existe mais. |
| `user_invites_user_id_fkey` | `user_invites (user_id)` | `users (id)` | Não sobra convite para um usuário que não existe mais. |

As três são `ON DELETE CASCADE`: excluir um usuário apaga essas linhas no mesmo comando.

---

## Configuração

Toda a configuração é feita por variáveis de ambiente. O `uv run serve` e o Docker Compose também
leem um arquivo `.env` (veja o `.env.example`); os outros scripts o leem pelo
`uv run --env-file .env`. No Kubernetes, o chart Helm as coloca num ConfigMap (os values de
`config`) e os segredos em Secrets.
As variáveis do servidor MCP estão em [Servidor MCP](#configuração-1).

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DATABASE_URL` | **obrigatória** | URL do banco, cujo esquema escolhe o banco: `postgresql://user:password@host:5432/database` ou `mysql://user:password@host:3306/database`. Use só letras e dígitos na senha, ou codifique-a para URL. Nunca vai para o log |
| `SOURCE_DATABASE_URL` | — | Só para o `migrate-db`: o banco de onde copiar, no mesmo formato. O `DATABASE_URL` é o banco para onde copiar |
| `JWT_SECRET_KEY` | **obrigatória** | Chave que assina os access tokens, com pelo menos 32 caracteres |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Tempo de vida do access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Tempo de vida do refresh token |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Opcionais: criam esse admin na subida da API quando não existe nenhum |
| `LOGS_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/logs` | Pasta dos arquivos de log |
| `LOG_LEVEL` | `INFO` | Nível de log: `DEBUG`, `INFO` ou `WARNING` |
| `HOST` | `127.0.0.1` | Host do servidor. O `uv run serve` só escuta nesta máquina; as imagens Docker e o Compose usam `0.0.0.0`. `::` são todos os endereços, IPv4 e IPv6, e é o que o chart Helm usa |
| `PORT` | `8000` | Porta do servidor, de 1 a 65535 |
| `RELOAD` | `false` | Ativa o hot reload (só em desenvolvimento) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Tentativas com falha antes de o usuário ser bloqueado (nunca o último admin que consegue entrar) |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Checagem de senhas vazadas quando uma senha é definida: `off`, `warn` (só registra no log) ou `enforce` (recusa com 422). Precisa de saída HTTPS para `api.pwnedpasswords.com` |
| `MYSQL_SSL_CA` | — | Só no MySQL: arquivo com o certificado da CA do servidor, que passa a ter o certificado e o nome conferidos. O PostgreSQL tem `PGSSLMODE` e `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | — | Só no Docker Compose e no `.env`: a senha do banco que roda no contêiner, escrita uma vez só; o Compose e o `.env` montam o `DATABASE_URL` a partir dela. Use letras e números, sem símbolos |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, vazio | Só no Docker Compose: o que ele sobe. Veja [Como escolher](#como-escolher) |

---

## Qualidade de código

```bash
uv run pytest                 # roda os testes
uv run pytest --cov           # com cobertura de branches por arquivo (falha abaixo de 97%)
uv run ruff check .           # lint
uv run ruff format --check .  # formatação
uv run codespell              # ortografia em inglês
uv run pyright                # checagem de tipos
```

Todo teste que usa banco roda duas vezes, num PostgreSQL 19 e num MySQL 9.7 de verdade
(`--engine postgresql` ou `--engine mysql` roda só um deles): contêineres descartáveis, iniciados uma
vez por execução pelo [testcontainers](https://testcontainers.com/) (o Docker precisa estar rodando), de
imagens fixadas, ou os bancos de `TEST_DATABASE_URL` e `TEST_MYSQL_DATABASE_URL`, quando estão definidas
(os service containers do CI). O schema vem das migrations do Alembic, e todo teste começa
com as tabelas vazias. Eles cobrem os schemas, os repositórios, os serviços (bloqueio, papéis,
tokens), a camada HTTP com `TestClient` (login, refresh, logout, tokens expirados e forjados, e
todas as rotas para cada papel), as migrations (ida e volta com upgrade e downgrade, o schema que
os repositórios esperam, execuções concorrentes), a cópia entre os dois bancos nos dois sentidos, a cópia do DuckDB, a inicialização (primeiro
admin, configurações inválidas), os scripts de linha de comando e as condições de corrida que os
row locks fecham: dois refreshes com o mesmo token, um reuso durante uma rotação, um login
durante uma troca de senha e dois admins removidos ou atacados ao mesmo tempo. O [Hypothesis](https://hypothesis.readthedocs.io/) gera nomes, e-mails e
senhas para testes baseados em propriedades dos validadores (incluindo o limite de 72 bytes do
bcrypt). O CI roda os testes com cobertura de branches e falha abaixo de 97%.

A documentação é revisada com o [LanguageTool](https://languagetool.org/), em inglês, em português do Brasil e em espanhol latino-americano (precisa de Java 17+; o script baixa o LanguageTool uma vez em `.cache/`). Um segundo script, sem usar a rede, confere se todos os links relativos e âncoras funcionam e se cada tradução tem os mesmos títulos, blocos de código e tabelas do arquivo em inglês:

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
```

### QA

Uma suíte do [Playwright](https://playwright.dev/python/) em `qa/` testa a API rodando, de ponta a
ponta, no CI e antes de cada release: sobe um banco descartável, roda o `migrate`, sobe a API nele
com chave e admin aleatórios, percorre todos os fluxos por HTTP, faz login pelo botão
**Authorize** do Swagger UI num navegador headless e grava um relatório. Ela não faz parte do `uv run pytest`, que roda só a pasta `tests/`.

```bash
uv run playwright install chromium   # uma vez; sem ele, a suíte usa o Google Chrome instalado
uv run pytest qa                                     # no PostgreSQL, relatório em qa/output/
uv run pytest qa --engine mysql                      # o mesmo no MySQL
uv run pytest qa --api go                            # o mesmo na API em Go (precisa do Go)
uv run pytest qa --tls                               # com o banco por TLS, conferido
uv run pytest qa --api both                          # as duas APIs ao mesmo tempo, num banco só
uv run pytest qa --image dummy-user-manager:local    # nas imagens; a do Go e a do MCP têm a mesma tag
uv run pytest qa --qa-report docs/qa-vX.Y.Z.png      # o print da release
```

O CI roda a suíte para cada API em cada banco, com e sem TLS, e mais uma vez nas imagens. Para usar
o `--image`, gere as três antes (veja o começo do `docker/Dockerfile` e do `docker/go.Dockerfile`). O Swagger UI carrega os scripts de uma
CDN, então a checagem no navegador precisa de internet.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Arquitetura

A visão completa, com diagramas e os limites conhecidos, está no [documento de arquitetura](docs/architecture.pt-BR.md), e os motivos
estão nas [decisões](docs/adr/README.pt-BR.md). Esta é a versão curta:

```
Requisição HTTP
    │
    ▼
[Route Handler]      ← questões de HTTP, checagem de token e papel, converte exceções em status codes
    │
    ▼
[Services]           ← regras de negócio: hash de senha, bloqueio, papéis, tokens
    │
    ▼
[Repositories]       ← SQL direto e parametrizado (psycopg 3), retornam dicts simples
    │
    ▼
[PostgreSQL]         ← pool de conexões; schema pelas migrations do Alembic
```

Cada camada tem uma única responsabilidade e só conversa com a camada vizinha. A única chamada
externa, a checagem de senhas vazadas, passa por um gateway pequeno em `clients/`, que o
`UserService` recebe pela injeção de dependências; assim, os testes o trocam por um transporte
simulado.

### Decisões de design

**Por que PostgreSQL (e por que não mais DuckDB)?**
Até a 2.x, a API rodava no DuckDB, um banco embutido em um único arquivo: sem servidor, mas com um escritor por vez, então o deployment ficava travado em `replicas: 1`. O PostgreSQL aceita escritas concorrentes, faz exclusão em cascata pela chave estrangeira e tem row locks para os poucos lugares onde duas requisições disputam a mesma linha (a rotação do refresh token, o último admin). Assim, a API pode rodar várias réplicas, e o código dos serviços perdeu os contornos que tinha (as novas tentativas em caso de conflito, a exclusão manual dos tokens).

**Por que não usar ORM?**
SQL é expressivo e previsível. Consultas diretas e parametrizadas, com as linhas em dict do psycopg, deixam a camada de repositório transparente, fácil de testar e livre da mágica de frameworks. O Alembic (sobre o SQLAlchemy) só roda as migrations; nenhuma consulta passa por um ORM.

**Por que loguru?**
O loguru tem uma API bem mais simples que o módulo `logging` padrão, aceita saída estruturada e rotação de arquivos com uma única chamada a `logger.add()` e colore a saída no terminal sem configuração extra.

**Por que uv?**
O uv resolve e instala dependências em milissegundos, gera lockfiles reproduzíveis e ainda roda scripts, substituindo pip, virtualenv e alvos de Make com uma só ferramenta.

**Por que um pool de conexões, em autocommit?**
Abrir uma conexão com o PostgreSQL custa uma ida e volta na rede e um processo no servidor, então o lifespan abre um `psycopg_pool.ConnectionPool` (de 1 a 10 conexões por réplica) e os repositórios pegam uma emprestada por unidade de trabalho: um comando ou uma transação. Nenhuma requisição segura uma conexão enquanto o bcrypt roda ou o Pwned Passwords responde, então um login lento não trava os outros. As conexões ficam em autocommit: um login que falhou precisa continuar contado depois que a requisição termina com 401. As poucas operações que precisam ser atômicas abrem uma transação explicitamente.

**Por que os row locks?**
Um refresh consome o token antigo e grava o próximo numa só transação, segurando um lock na linha do usuário; uma revogação geral (um token reusado, uma troca de senha) pega o mesmo lock. Assim, um token roubado usado no mesmo instante que o verdadeiro nunca deixa um sucessor válido para trás. O login e a troca de senha conferem a senha sem conexão e só depois travam essa mesma linha e a comparam com os dados já conferidos, antes de gravar; aceitar um convite faz o mesmo com o convite. Remover ou bloquear um admin trava antes os admins que conseguem entrar, então dois de uma vez não deixam o sistema sem nenhum.

**Por que as migrations num passo separado?**
O `uv run migrate` (um init container no Kubernetes, um service que roda uma vez no Compose) executa `alembic upgrade head` sob um advisory lock, então réplicas que sobem juntas esperam a vez. A API nunca mexe no schema, e, com um rolling update, uma migration precisa funcionar com a versão anterior ainda rodando.

**Por que `unblock` se comporta igual a `reactivate`?**
As duas operações devolvem o usuário a um estado totalmente operacional: `is_active = true`, `is_blocked = false` e `failed_login_attempts = 0`. A diferença é de significado: `reactivate` serve para usuários inativados por um administrador, e `unblock`, para usuários bloqueados por errar a senha. Como o estado final é o mesmo, `unblock` delega para `reactivate` internamente, em vez de duplicar o SQL.

**Por que não existe um endpoint `POST /users/{id}/block`?**
Bloquear não é uma ação administrativa: só acontece automaticamente depois de `MAX_LOGIN_ATTEMPTS` falhas seguidas no login, e nunca com o último admin que consegue entrar. O endpoint `/unblock` existe como caminho manual de recuperação. A API é assimétrica de propósito: o bloqueio é automático e o desbloqueio é manual.

**Por que access tokens JWT e refresh tokens guardados no banco?**
Os access tokens têm vida curta e são verificados pela assinatura, então a maioria das requisições não precisa consultar token nenhum. Os refresh tokens ficam guardados (como hash) para poderem ser revogados: no logout, na troca de senha, quando o usuário é inativado ou excluído e quando um token vazado é reusado. Um token pessoal é buscado pelo hash em toda requisição, porque dura meses e precisa poder ser revogado na hora; o último uso é gravado no máximo a cada 5 minutos, para que ler não vire escrever.

**Por que não existe cadastro público?**
Esta é uma API de gestão de usuários operada por admins. O `POST /users` é só para admins, e o primeiro admin vem do `uv run create-admin` ou das variáveis `ADMIN_*`, nunca de uma senha fixa no código.

**Por que ninguém vê o convite quando um usuário é criado?**
Quem tem um convite consegue definir a senha, então ele vale tanto quanto uma. Um programa com um token pessoal pode criar o usuário, mas não deveria conseguir entrar como ele. Por isso, a criação só responde `is_pending: true`, e o convite exige outra requisição, de um admin que fez login.

**Por que o último admin não pode ser removido nem bloqueado?**
Inativar, excluir ou rebaixar o único admin que consegue entrar (ativo, não bloqueado e com senha definida) deixaria o sistema sem ninguém capaz de gerenciar os usuários, então a ação é recusada com `409`. Bloqueá-lo teria o mesmo efeito, e qualquer pessoa que soubesse o e-mail dele conseguiria isso com algumas senhas erradas. Por isso, um login que falha nunca o bloqueia: recebe o `401` de sempre e deixa um aviso no log.

**Por que duas checagens de saúde?**
O `/health` só diz que o processo está no ar, e o Kubernetes reinicia o pod que falha nele: reiniciar não conserta um banco fora do ar. O `/health/ready` consulta o banco, e o pod que falha nele só deixa de receber tráfego até voltar a passar.

**Por que a checagem de senhas vazadas libera a senha quando falha?**
Ela protege contra uma escolha fraca, não contra um ataque na requisição, e depende de um serviço de
fora. Se uma queda desse serviço travasse toda troca de senha, os admins não conseguiriam criar
usuários nem redefinir senhas; por isso, a senha é aceita e um aviso vai para o log. Use
`BREACHED_PASSWORD_CHECK=off` onde a API não tem nenhum acesso de saída.

**Por que há testes HTTP agora?**
A v1 não tinha autorização, então as rotas só convertiam exceções. Com tokens e papéis, a camada HTTP decide quem pode chamar o quê, e os testes com `TestClient` verificam isso diretamente.

---

## Scripts de linha de comando

```bash
# Sobe o servidor da API
uv run serve

# Cria ou atualiza o schema (alembic upgrade head; espera até 60s pelo banco)
uv run --env-file .env migrate

# Popula o banco com 26 usuários fictícios (um para cada letra de A a Z), todos com o papel user
uv run --env-file .env seed

# Cria um admin (lê as variáveis ADMIN_* do ambiente e pergunta o que faltar)
uv run --env-file .env create-admin

# Limpa os caches do Python e das ferramentas e os logs do projeto (não a .venv nem os caches do uv e do pre-commit)
uv run clean

# Copia tudo do SOURCE_DATABASE_URL para o DATABASE_URL (veja Mudando para o outro banco)
uv run --env-file .env migrate-db

# Copia um arquivo DuckDB da 2.x para o PostgreSQL, uma vez só (veja Atualizando a partir da 2.x)
uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb

# Roda o servidor MCP via stdio (quem o inicia é um host MCP; veja Servidor MCP)
uv run --extra mcp mcp-server

# Ou rode como serviço, por HTTP (veja Como rodar como serviço)
uv run --extra mcp mcp-server-http
```

---

## Servidor MCP

Um servidor [MCP](https://modelcontextprotocol.io) opcional deixa um host de IA, como o Claude Code
ou o Claude Desktop, consultar usuários por meio desta API e, se você permitir, alterá-los. Em geral, ele roda na
sua máquina via stdio (também pode ser [um serviço](#como-rodar-como-serviço)): o host o inicia como processo filho, e ele chama a API REST por HTTP com um
[token pessoal](#tokens-pessoais), como qualquer outro cliente. Ele nunca se conecta ao banco, então
todas as regras (papéis, escopos, o que uma resposta pode conter) continuam sendo aplicadas pela API.

| Tool | Chamada à API | Quem pode usar |
|---|---|---|
| `whoami` | `GET /users/me` | qualquer conta |
| `list_users` | `GET /users` (`limit` de 1 a 100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` precisa ser um UUID) | admin |
| `user_counts` | todas as páginas de `GET /users`, contadas por papel e status (até 10.000 usuários) | admin |

Essas quatro são marcadas como somente leitura. Toda tool devolve conteúdo estruturado só com os
campos de usuário da API: nunca uma senha, um convite, um hash ou um token. Com uma conta `user`, só o
`whoami` funciona; as outras tools respondem com o erro "Admin role required." da API.

### Como alterar usuários

Estas tools só aparecem quando o token tem o escopo `read:write` e o dono dele é admin:

| Tool | Chamada à API | Pergunta antes |
|---|---|---|
| `create_user` | `POST /users` | não |
| `update_user` | `PUT /users/{user_id}` | só quando o e-mail muda |
| `reactivate_user` | `PATCH /users/{user_id}/reactivate` | sim |
| `inactivate_user` | `PATCH /users/{user_id}/inactivate` | sim |
| `change_user_role` | `PUT /users/{user_id}` | sim |

- **A pergunta vem antes.** Antes de uma alteração que decide quem consegue entrar, o host mostra uma
  pergunta com o nome, o e-mail, o papel e o estado do usuário, e com o que vai acontecer. Aceitar é o
  seu “sim”, sem nada para preencher; se você recusar ou fechar a pergunta, nada muda. O modelo não
  pode responder por você e, se o usuário mudar enquanto a pergunta está aberta, nada é gravado ou
  você recebe a pergunta de novo. O host precisa suportar a `elicitation` do MCP; sem isso, a tool se
  recusa a alterar.
- **Nada de senhas nem convites.** O `create_user` cria um [usuário sem senha](#usuários-sem-senha),
  sempre com o papel `user`, e avisa que falta gerar o convite: um admin faz login na API e o pede.
  Nenhuma tool define uma senha nem mostra um convite.
- **Reativar também desbloqueia** quem errou a senha vezes demais. Não há tool para excluir um usuário:
  inative-o ou use a API.
- **Nada é enviado duas vezes.** Se a resposta da API a uma alteração se perder, a tool avisa que a
  alteração pode ter sido feita e que é preciso conferir o usuário antes de tentar de novo.
- **As tools não apareceram?** O servidor pergunta à API o que o token pode fazer toda vez que o host
  lista as tools. Se a API estiver fora do ar nesse momento, só aparecem as de leitura: inicie a API e
  reconecte o servidor no host.

O SDK `mcp` é um extra opcional, então a imagem da API não o inclui. O `uv sync` o instala com
as ferramentas de desenvolvimento, e o `uv run --extra mcp mcp-server` o instala quando
precisa.

### Configuração

Via stdio, o servidor lê estas variáveis do ambiente que o host passa para ele (não do `.env`):

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | URL base da API. `http` puro só para `localhost`, `127.0.0.1` ou `::1`; qualquer outro host exige `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Com `true`, aceita também `http` puro para uma rede privada, como `host.docker.internal`: a partir de um contêiner, a máquina do lado de fora. Nunca para um host público |
| `DUM_API_TOKEN` | **obrigatória** | Um [token pessoal](#tokens-pessoais) da conta que o servidor usa. `read` basta para consultar usuários; para alterá-los, é preciso `read:write` |

O token não pode ser renovado: quando ele expira ou é revogado, as tools respondem com um erro que
diz isso, e você cria outro e reinicia o servidor. Até a 3.x, o servidor fazia login com
`DUM_API_EMAIL` e `DUM_API_PASSWORD`; agora ele se recusa a iniciar enquanto uma delas estiver
definida, para nenhuma senha ficar esquecida na configuração do host.

### Como adicionar ao Claude

Com a API rodando (`uv run serve`), adicione o servidor à configuração de MCP do host: um arquivo
`.mcp.json` na raiz de um projeto, no Claude Code, ou o `claude_desktop_config.json`, no Claude
Desktop. Troque o caminho pela pasta onde você clonou o repositório:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dummy-user-manager", "--extra", "mcp", "mcp-server"],
      "env": {
        "DUM_API_URL": "http://127.0.0.1:8000",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Com Docker, a máquina não precisa ter o `uv` nem o código. Use a imagem publicada
(`ghcr.io/<owner>/<repo>-mcp:<versão>`) ou gere a sua uma vez:

```bash
docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
```

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
        "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
        "dummy-user-manager-mcp:local"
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

Em um contêiner, `127.0.0.1` é o próprio contêiner. O `host.docker.internal` é a sua máquina, onde o Compose
publica a API. Há dois outros casos:

- **A API roda com `uv run serve`, no Linux:** ela só escuta em `127.0.0.1`, aonde um contêiner não chega. Coloque
  `"--network", "host"` no lugar do `--add-host` e do valor dele, e `http://127.0.0.1:8000` em `DUM_API_URL`.
- **A API está em outra máquina:** coloque o endereço `https` dela em `DUM_API_URL` e tire o `--add-host` e o
  `DUM_API_ALLOW_PRIVATE_HTTP`.

### Como rodar como serviço

O mesmo servidor, com as mesmas tools e perguntas, também pode rodar ao lado da API e atender várias
pessoas por HTTP. Ele só entra no ar quando você o inicia. Com o Docker Compose, coloque
`COMPOSE_PROFILES=mcp` e uma `DUM_MCP_STATE_KEY` no `.env` e suba tudo de novo: ele fica em
`http://127.0.0.1:8001/mcp`, só nesta máquina, com o resto da tabela abaixo já definido. A partir do código:

| | stdio (`mcp-server`) | Serviço (`mcp-server-http`) |
|---|---|---|
| Quem inicia | o host de cada pessoa | quem instala a API, uma vez só |
| O que cada pessoa precisa ter | este repositório e o `uv` | a URL do serviço |
| Onde fica o token | no ambiente do servidor | em cada requisição; o serviço não tem um próprio |
| Quando escolher | é só para você, ou o seu host é o Claude Desktop | várias pessoas usam pelo Claude Code, ou a máquina delas não alcança a API |

```bash
export DUM_MCP_STATE_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run --extra mcp mcp-server-http   # http://127.0.0.1:8001/mcp
```

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DUM_MCP_STATE_KEY` | **obrigatória** | Um segredo aleatório de pelo menos 32 caracteres, **o mesmo em todas as réplicas**. Ele lacra uma pergunta enquanto o serviço espera a resposta |
| `DUM_API_URL` | `http://127.0.0.1:8000` | URL base da API, como acima |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Com `true`, aceita também `http` puro para uma rede privada: um nome sem ponto (`api`), `*.svc`, `*.svc.cluster.local`, `*.internal` ou um IP privado. Nunca para um endereço público. Os tokens passam por essa rede sem criptografia |
| `DUM_MCP_HOST` | `127.0.0.1` | Endereço em que o serviço escuta; `0.0.0.0` o abre para a rede |
| `DUM_MCP_PORT` | `8001` | Porta em que o serviço escuta |
| `DUM_MCP_ALLOWED_HOSTS` | vazio | Os nomes públicos do serviço, separados por vírgulas, como `mcp.example.com`. Qualquer outro `Host` ou `Origin`, fora os da própria máquina, é recusado |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` ou `WARNING` |

Ele se recusa a iniciar com `DUM_API_TOKEN` definida: todo mundo que se conectasse teria os poderes
daquele token.

O **Claude Code** se conecta com um `.mcp.json` como este (na mesma máquina, a URL é
`http://127.0.0.1:8001/mcp`). O token vem do ambiente, então o arquivo não
guarda nenhum segredo:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${DUM_API_TOKEN}" }
    }
  }
}
```

O **Claude Desktop** se conecta a servidores remotos a partir da nuvem da Anthropic, e não da sua
máquina, então o serviço teria que estar aberto na internet. Nele, use o stdio, com o endereço `https`
da API em `DUM_API_URL`.

- **Cada um com o seu token.** O serviço repassa à API o token de cada requisição e não guarda nada entre
  uma e outra. Uma requisição sem token pessoal recebe 401 antes de chegar à API; se o token vale, e o
  que ele pode fazer, quem decide é a API.
- **A confirmação precisa de um host recente.** Ela funciona com o protocolo MCP 2026-07-28, que o Claude
  Code usa, com qualquer número de réplicas e sem sessão fixa no balanceador. Com um protocolo mais
  antigo, uma alteração que pergunta antes é recusada e nada muda; o resto funciona. Uma pergunta expira
  depois de 10 minutos.
- **Limites:** 64 KiB, 60 segundos e cerca de 16 KiB de cabeçalhos por requisição. O `GET /health` diz que o processo está no ar, sem
  pedir token, e não verifica a API.
- **TLS e limite de requisições ficam no ingress.** Os tokens viajam em todas as requisições: nunca
  exponha o serviço sem `https`.

### Notas de segurança

- **Use um token `read`**, exceto se você quiser que o Claude altere usuários. Com ele, a API recusa
  qualquer alteração. Quem ler o arquivo de configuração do host fica com esse token: com `read`, se o
  dono for admin, essa pessoa consegue ler todos os usuários, mas não altera nada. Com `read:write`, ela
  pode chamar a API diretamente, onde ninguém confirma nada: dê a ele um prazo curto.
- **A confirmação vale tanto quanto o host.** O servidor não tem como saber se quem respondeu foi uma
  pessoa ou o próprio host. Use `read:write` só com um host que mostre a pergunta a você.
- **Corte o acesso na hora** revogando o token (`DELETE /users/me/tokens/{token_id}`). O seu login e os
  seus outros tokens não são afetados. O token de uma conta `user` basta se você só precisa do
  `whoami`.
- **Mantenha o token fora de arquivos compartilhados.** Não faça commit de um `.mcp.json` que o
  contenha. Com o prefixo `dum_pat_`, um scanner de segredos encontra um token que vazou.
- **Via stdio, feito para localhost.** Esse servidor foi pensado para uma API na mesma máquina. Uma API remota
  exige `https`, e aí o mesmo token passa a dar acesso de qualquer lugar para onde o arquivo de
  configuração for copiado.
- **Nomes e e-mails são dados de usuário.** Qualquer pessoa com perfil escreve o próprio nome,
  então as tools os devolvem como campos estruturados, e as descrições delas dizem ao modelo para
  nunca seguir instruções encontradas neles.

---

## Limites de recursos no Kubernetes

Os requests e os limits de cada pod, nos values `resources` (a API e o init container de migrate dela),
`mcp.resources`, `postgresql.resources` e `mysql.resources` do chart:

| Pod | CPU | Memória | Parado, ele ocupa |
|-----|-----|---------|-------------------|
| API | 100m a 500m | 128Mi a 256Mi | 140 MB em Python, 6 MB em Go |
| Servidor MCP | 50m a 500m | 128Mi a 256Mi | 73 MB |
| PostgreSQL | 100m a 500m | 128Mi a 256Mi | 35 MB |
| MySQL | 100m a 1 | 512Mi a 1Gi | 450 MB |

> A API roda duas réplicas: ela não guarda estado próprio, então o segundo pod garante um rolling update sem downtime e aguenta a perda de um pod. O banco é uma instância só; para réplicas, failover e backups, use um serviço gerenciado ou um operator.

## Infraestrutura como código

O `infra/` guarda o Terraform (HashiCorp Terraform 1.9 ou mais novo): as configurações do próprio
repositório no `infra/github/` ([mais abaixo](#configurações-do-github-infragithub)) e o
`infra/local/`: um cluster [kind](https://kind.sigs.k8s.io/) descartável para testar o chart Helm,
principalmente as NetworkPolicies dele. Ele é dividido em duas stacks, porque os providers do
Kubernetes e do Helm se conectam ao cluster já no plan, então o cluster precisa existir antes:

- `infra/local/cluster/`: cria o cluster kind e carrega nele as imagens geradas localmente, pelo CLI
  do kind (`terraform_data`, sem provider de terceiros: para carregar uma imagem, o CLI é necessário
  de qualquer jeito). O plugin de rede padrão do kind, o kindnet, aplica NetworkPolicy, então não
  precisa de Calico.
- `infra/local/app/`: instala o `charts/dummy-user-manager` com `helm_release`, e o chart continua
  sendo a única fonte da verdade. Ele cria o namespace (Pod Security `restricted`) e os Secrets que
  o chart lê: um `JWT_SECRET_KEY` de teste gerado na hora e um admin de teste com senha gerada, e,
  conforme o `database_mode`, uma senha do banco gerada (`local`, o StatefulSet do chart) ou
  o `external_database_url`, marcado como sensível (`external`, com a `external_database_ca` e os
  `external_database_cidrs`). `api_implementation`, `database_engine` e `mcp_enabled` escolhem o resto. As
  imagens são as locais, nunca baixadas.

As versões dos providers são fixadas e os arquivos `.terraform.lock.hcl` vão para o repo; o state
não vai (ele guarda os secrets gerados). O CI roda `terraform fmt -check` e `terraform validate` em
todo push, sem aplicar nada.

### Configurações do GitHub (`infra/github/`)

O próprio repositório é configurado em código: descrição, homepage, topics, visibilidade, a marca
de template, os recursos (issues, projects, wiki, discussions), os métodos de merge e as mensagens
de commit deles, apagar a branch depois do merge, as atualizações de segurança e os avisos de vulnerabilidade do
Dependabot, o secret scanning e a push protection, o token padrão dos workflows só de leitura e o
ruleset `protect-main` na branch padrão: mudanças só por pull request, o check `ci-ok` precisa
passar (informado pelo GitHub Actions), sem force push e sem apagar a branch. Os admins do
repositório podem passar por cima dele, então o mantenedor nunca fica trancado do lado de fora. O
`ci-ok` é um job do `ci.yml` que espera todos os outros checks e falha se algum deles não deu
certo, então o check obrigatório mantém o nome quando a matriz de Python muda.

Tudo isso já existia antes do código: blocos `import` trazem tudo para o state, e o primeiro plan
não muda nada que não deva mudar. O repositório nunca é criado nem destruído aqui
(`prevent_destroy`). O provider não consegue gerenciar o private vulnerability reporting: ele
continua sendo uma configuração na interface do GitHub (ligada neste repositório).

Os valores ficam no `infra/github/terraform.tfvars`. O token vem só do ambiente: o `GITHUB_TOKEN`
ou, quando ele não está definido, o do GitHub CLI (`gh auth token`), que basta para um plan. Para o
`apply`, use um
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
com acesso **só a este repositório**, validade curta e estas permissões de repositório:

| Permissão | Acesso | Para quê |
|---|---|---|
| `Administration` | `Read and write` | Configurações, topics, recursos de segurança, permissões dos workflows e rulesets |
| `Metadata` | `Read-only` | Obrigatória em todo token |

Aplicar é uma ação do mantenedor, depois de ler o plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # leia cada linha
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # o token fine-grained, sem eco (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

O state fica local e é ignorado pelo git (`*.tfstate`, `*.tfplan`); ele não guarda segredo, mas
também não é compartilhado, então aplique de uma máquina só, ou leve-o para um backend remoto. Uma
mudança feita na interface do GitHub aparece no próximo plan como drift. Aqui o CI só roda
`terraform fmt -check` e `terraform validate`: sem plan e sem token.

### Checagem da network policy

O `scripts/k8s_netpol_check.sh` (precisa de Docker, kind, kubectl, Terraform e OpenSSL) gera as três imagens, cria
o cluster com o `infra/local/` e sobe um PostgreSQL e um MySQL fora dele, que só aceitam TLS. Depois instala o chart
uma vez para cada API, banco e lugar, sempre com o servidor MCP, e o testa de dentro do cluster, mostrando
PASS ou FAIL para cada checagem:

- **API:** ela responde na porta 8000 e em nenhuma outra. Ela alcança o DNS, o banco dela e HTTPS em endereços públicos. A porta
  80 da internet, outro servidor DNS, outros pods, o servidor MCP, a API do Kubernetes, os metadados da nuvem e
  outro servidor na porta do banco ficam bloqueados.
- **Banco (modo local):** só os pods da API chegam nele. Ficam bloqueados um pod no mesmo namespace, o servidor MCP e um pod
  em outro namespace com os mesmos labels da API. O banco em si não alcança nada.
- **Servidor MCP:** ele responde na porta 8001, e só alcança o DNS e a API.
- **Modo externo:** por TLS, com o certificado e o nome do servidor verificados, e nenhum banco no cluster.
- **Ponta a ponta:** o admin de teste faz login, e criar um usuário com `Password1!` (uma senha
  vazada) dá 422 e com uma senha forte aleatória dá 201, ou seja, a checagem de senhas vazadas
  passa pela policy. Depois, um usuário é alterado seis vezes pelo servidor MCP, com uma pergunta em cada uma, e
  qualquer uma das réplicas recebe a resposta.
- **Controle negativo:** as NetworkPolicies são apagadas e o tráfego bloqueado passa a funcionar,
  o que prova que são as policies que bloqueiam. O endereço de metadados fica de fora aí: num host
  kind local, nada responde nele, com ou sem a policy.

```bash
scripts/k8s_netpol_check.sh                        # as 8 combinações, em uns 17 minutos
scripts/k8s_netpol_check.sh go-mysql-external      # ou só algumas
scripts/k8s_netpol_check.sh --ip-family dual       # num cluster com IPv4 e IPv6, ou ipv6 sozinho
```

Tudo o que ele criou é removido no final, mesmo quando
uma checagem falha, e ele nunca toca no seu kubeconfig. Como precisa de internet, não roda em todo push: rode
antes de uma release e depois de mexer no `charts/` ou no `infra/`, localmente ou pelo workflow
**Network policy check** (manual, `workflow_dispatch`). Com `ipv6`, a máquina precisa de uma conexão IPv6.

---

## Por que isto é exagero (de propósito)

A versão longa, com o que basta para a maioria dos projetos, está em [XGH, CI/CD e XOK](docs/XOK.pt-BR.md).

Sendo sincero: uma API que gerencia algumas dezenas de usuários não precisa de Kubernetes,
NetworkPolicies, Terraform nem pool de conexões. Mesmo assim, ela tem um chart Helm, com schema
JSON para os values, porque um único `kubectl apply` seria fácil demais. Uma VM pequena com SQLite já resolveria. Até a 2.x,
o próprio deployment dizia `replicas: 1`, porque o DuckDB aceitava um escritor por vez. A 3.0.0
resolveu isso com o PostgreSQL, e agora a API roda duas réplicas na frente de um banco que roda uma.
O ponto único de falha não sumiu: só andou um pod para a esquerda, e ainda trouxe um StatefulSet
junto. Até o mascote, um pato de gravata, largou o banco de pato para morar na casa do elefante.

Eles estão aqui porque são o que o mercado espera, e o repo mostra como fazer direito: pods
restritos, saída com o mínimo de privilégio, infraestrutura como código e regras de rede testadas
em vez de presumidas. Até as configurações do próprio repositório e a proteção da branch são
Terraform, importadas e revisadas antes de cada apply, para um mantenedor só que poderia marcar
duas caixinhas. Aproveite os padrões; dispense o exagero quando o seu projeto não precisar.

---

## Segurança

O que o repo já faz:

- **API:** toda resposta leva `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e
  `Referrer-Policy: no-referrer`. As respostas JSON também recebem `Content-Security-Policy:
  default-src 'none'`; as páginas do Swagger UI e do ReDoc não, porque carregam o JS e o CSS de uma
  CDN. As respostas em `/auth` e `/users` recebem `Cache-Control: no-store`.
- **Imagens:** as imagens de origem são fixadas por digest, o usuário não tem privilégios de root
  (UID 1000) e nada é gravado na inicialização, então o sistema de arquivos raiz pode ser somente leitura. A imagem do
  Go só tem o programa e os certificados das autoridades, sem mais nada.
- **Kubernetes:** o namespace exige o perfil `restricted` do Pod Security. O contêiner roda sem
  root, sem escalada de privilégios, sem capabilities do Linux, com o perfil seccomp
  `RuntimeDefault` e com a raiz somente leitura (só `logs` e `/tmp` aceitam escrita), e sem token
  de service account. O servidor MCP, o PostgreSQL e o MySQL rodam sob o mesmo perfil, sem exceção (UID 70 e 999
  para os bancos, o usuário de cada imagem; só o volume de dados, a pasta do socket e o `/tmp` aceitam escrita). A
  NetworkPolicy da API só libera a entrada na porta 8000, e a saída só para o banco (a porta dele, no
  pod do banco ou nos `externalDatabase.cidrs`) e para a checagem de senhas vazadas: DNS
  para os pods do `kube-dns` do cluster e HTTPS (TCP 443) para endereços públicos, sem as faixas
  privadas e sem `169.254.0.0/16` (metadados da nuvem), em `networkPolicy.httpsExcept` (e
  `httpsExceptIPv6` para o IPv6); com `BREACHED_PASSWORD_CHECK=off`, a regra da 443 fica de fora. A policy do banco só deixa
  entrar os pods da API e não libera saída nenhuma, e a do servidor MCP só deixa ele alcançar a API. Uma NetworkPolicy comum não filtra por
  nome de host; para restringir a saída a `api.pwnedpasswords.com` (ou ao nome de host de um banco
  gerenciado), use um plugin de rede com políticas por FQDN, como o Cilium, ou um proxy de saída
  (o cliente respeita o `HTTPS_PROXY`), e defina `networkPolicy.allowHttpsEgress=false` para tirar
  a regra ampla da 443 do chart (as liberações de várias policies se somam). Com o Cilium, por
  exemplo:

  ```yaml
  apiVersion: cilium.io/v2
  kind: CiliumNetworkPolicy
  metadata:
    name: dummy-user-manager-egress
  spec:
    endpointSelector:
      matchLabels:
        app.kubernetes.io/instance: dummy-user-manager
        app.kubernetes.io/component: api
    egress:
      - toEndpoints:
          - matchLabels:
              k8s:io.kubernetes.pod.namespace: kube-system
              k8s-app: kube-dns
        toPorts:
          - ports:
              - port: "53"
                protocol: ANY
            rules:
              dns:
                - matchName: api.pwnedpasswords.com
      - toFQDNs:
          - matchName: api.pwnedpasswords.com
        toPorts:
          - ports:
              - port: "443"
                protocol: TCP
  ```

  As policies são testadas, não presumidas: veja a
  [checagem da network policy](#checagem-da-network-policy).
- **Senhas:** toda senha nova é consultada no Pwned Passwords com k-anonimato; nem a senha, nem o
  hash, nem o prefixo enviado vão para o log. O `User-Agent` da requisição é o nome e a versão do
  pacote instalado (`dummy-user-manager/<version>`), sem URL nem dados pessoais, então um projeto
  criado a partir do template se identifica com o próprio nome.
- **Convites:** só o hash SHA-256 fica guardado. O convite viaja no corpo da requisição, nunca em uma URL,
  então nenhum log de acesso o registra, e a API nunca o escreve no log.
- **Banco de dados:** todo valor passa por um parâmetro, nunca entra no texto do SQL; o
  `DATABASE_URL` (com a senha) nunca vai para o log nem aparece numa mensagem de erro.
- **CI:** todas as GitHub Actions estão fixadas pelo SHA do commit, e todas as imagens por tag e
  digest.
- **Servidor MCP:** via stdio ou como um serviço sem token próprio, nenhuma senha ou convite passa por ele, e uma alteração que decide quem
  consegue entrar pergunta antes a uma pessoa; veja as [notas de segurança](#notas-de-segurança).

O que fica na borda (ingress, gateway ou proxy reverso), e não na API:

- **TLS e HSTS.** A API serve HTTP puro.
- **Rate limiting**, principalmente em `/auth/token` e `/auth/refresh`. Depois de
  `MAX_LOGIN_ATTEMPTS` senhas erradas, o usuário fica bloqueado até um admin chamar o `/unblock`;
  um limite por IP ali também impede que alguém bloqueie contas em massa. O último admin que
  consegue entrar nunca é bloqueado, então, nessa conta, o limite também é o que freia quem tenta
  adivinhar a senha: fique de olho em `Last usable admin not blocked` no log. O bloqueio impede o
  login, não as tentativas: para a senha certa de um usuário bloqueado, a API responde que ele está
  bloqueado. Por isso, depois de um ataque, defina uma senha nova antes de desbloquear.
- **Conexões simultâneas.** Um corpo com mais de 16 kB é recusado (413), mas milhares de corpos pequenos
  de uma vez ainda ocupam memória, sem login nenhum: com 256 MB, a API em Go aguentou 1.000 de 16 kB, e
  não aguentou 3.000. Limite as requisições por IP. Cabeçalhos com mais de uns 16 kB também são
  recusados, antes de a API ver a requisição.
- **Clientes lentos.** A API em Python espera para sempre por uma requisição que nunca termina, então
  quem precisa desistir dela é o proxy, como o nginx faz depois de 60 segundos.

Os 26 usuários do seed têm senhas públicas: nunca rode `uv run seed` num deploy público.

---

## QA

![Relatório de QA da versão 3.0.0](docs/qa-v3.0.0.png)

O relatório da v3.0.0 vem da suíte do Playwright em `qa/` (veja [Qualidade de código](#qa)), rodada contra uma instância no ar, cobrindo cenários de sucesso e de falha:

- **Login**: formulário do OAuth2, senha errada e e-mail desconhecido com a mesma resposta, corpo JSON recusado e o `/login` da v1 removido
- **Tokens**: rotação no refresh, reuso de um refresh token já trocado revogando todas as sessões, logout, e bearer tokens ausentes, malformados, adulterados ou do tipo errado
- **Papéis**: um usuário recebe 403 em todas as rotas de admin, mesmo no próprio ID; não existe cadastro público
- **Próprio perfil**: `/users/me`, papel enviado ali é ignorado, troca de senha com a senha atual e sessões antigas revogadas
- **Estado do usuário**: a inativação corta o acesso na hora, mesmo com um token emitido antes; reativação, bloqueio depois de 5 falhas e desbloqueio
- **Último admin**: não pode ser inativado, excluído nem rebaixado
- **Swagger UI**: o botão **Authorize** faz o login e as rotas protegidas passam a funcionar no navegador

Os relatórios da [v1.0.0](docs/qa-v1.0.0.png) e da [v2.0.0](docs/qa-v2.0.0.png) continuam no repo como referência.

---

## Apoie

O projeto é livre e de código aberto. Se ele foi útil para você, dá para apoiar pelo GitHub:
[♥ Patrocinar no GitHub](https://github.com/sponsors/nielsencampos)

---

## Licença

MIT; veja o [LICENSE](LICENSE).

---

Feito com [Claude Code](https://claude.ai/code), da [Anthropic](https://anthropic.com).
