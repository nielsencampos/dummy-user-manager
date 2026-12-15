<p align="center">
  <img src="assets/logo.svg" alt="Logo do Dummy User Manager: um pato amarelo de gravata, cercado de avatares de usuários, ao lado do nome do projeto e das tecnologias que ele usa" width="640">
</p>

# Dummy User Manager

[English](README.md) · **Português (Brasil)**

> Um backend CRUD enxuto e pronto para produção para gerenciar usuários, feito com FastAPI, PostgreSQL e Python 3.13.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL 19](https://img.shields.io/badge/PostgreSQL-19-336791.svg)](https://www.postgresql.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## O que é isto?

O Dummy User Manager é uma API de gerenciamento de usuários que cobre o essencial de um serviço de backend de verdade: camadas bem definidas, validação de entrada, tratamento de erros, logs estruturados, contêineres e manifestos prontos para Kubernetes. Tudo isso sem o peso de um framework inchado ou de uma arquitetura exagerada.

O projeto é pequeno e fácil de ler de propósito. Cada camada é explícita: as rotas chamam os serviços, os serviços chamam os repositórios e os repositórios falam com o PostgreSQL. Não há ORM mágico nem abstração escondida.

> Escolhi um domínio simples de propósito, para que as decisões de engenharia fiquem fáceis de examinar. O objetivo do projeto não é a complexidade do negócio, e sim mostrar uma implementação limpa, um design moderno de API em Python, contêineres, testes e prontidão para deploy.

---

## Funcionalidades

- **Ciclo CRUD completo**: criar, consultar, atualizar, inativar, reativar, desbloquear e excluir usuários
- **OAuth2 + JWT**: fluxo de senha em `/auth/token` (funciona com o botão **Authorize** do Swagger), access tokens de vida curta, refresh tokens rotativos com detecção de reuso, e logout
- **Papéis**: o `admin` gerencia todos os usuários; o `user` só consulta e edita o próprio perfil e troca a própria senha
- **Bloqueio por tentativas**: conta as tentativas de login que falharam e bloqueia o usuário depois de N falhas seguidas
- **Checagem de senhas vazadas**: toda senha nova é consultada no Pwned Passwords do Have I Been Pwned com k-anonimato (só 5 caracteres do SHA-1 saem) e recusada quando aparece em um vazamento
- **Reativação e desbloqueio**: endpoints próprios para recuperar usuários inativados por um administrador ou bloqueados no login
- **Paginação e filtros**: listagem com limit/offset e filtros opcionais por nome, e-mail e status
- **Validação de entrada e tratamento de erros**: 400, 401, 403, 404, 409 e 422, todos cobertos
- **Logs estruturados**: loguru com rotação de arquivos por data e hora e nível configurável por variável de ambiente
- **Swagger UI**: documentação interativa da API em `/docs`, sem configuração extra
- **Docker**: `Dockerfile` e `docker-compose.yml` prontos para usar
- **PostgreSQL com migrations**: pool de conexões, SQL direto e parametrizado, chave estrangeira com cascata, row locks onde duas requisições disputam a mesma linha, e migrations com Alembic (`uv run migrate`)
- **Manifestos Kubernetes**: namespace (Pod Security `restricted`), configmap, deployment com hardening e duas réplicas que rodam as migrations num init container, um StatefulSet do PostgreSQL, services e NetworkPolicies
- **CI/CD**: pipeline no GitHub Actions com lint, formatação, ortografia, checagem de tipos, testes, revisão gramatical da documentação e push da imagem para o GHCR (o SHA do commit a partir da `main`; a versão a partir das tags `v*`; nunca `latest`)
- **Hooks de pre-commit**: codespell, ruff, pyright e checagens básicas dos arquivos
- **Documentação bilíngue**: em inglês e em português do Brasil, revisada com o LanguageTool
- **Scripts de linha de comando**: `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean` e `uv run migrate-from-duckdb`, registrados como entry points do projeto
- **Servidor MCP**: um [servidor MCP](#servidor-mcp) opcional e somente leitura, para o Claude consultar usuários pela API

---

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.13 |
| Gerenciador de pacotes | [uv](https://github.com/astral-sh/uv) |
| Framework web | FastAPI |
| Banco de dados | PostgreSQL 19 (psycopg 3 e o pool de conexões dele) |
| Migrations | Alembic |
| Validação | Pydantic v2 |
| Hash de senhas | bcrypt |
| Tokens | PyJWT (HS256) |
| Logs | loguru |
| Testes | pytest + testcontainers |
| Lint | ruff |
| Checagem de tipos | pyright |
| Contêineres | Docker + Kubernetes |
| Infraestrutura como código | Terraform + kind |

---

## Estrutura do projeto

```
src/
  dummy_user_manager/
    main.py                  # app FastAPI, lifespan (checa a config, abre o pool, cria o primeiro admin)
    api/
      dependencies.py        # conexão emprestada do pool, serviços, usuário atual e guarda de admin
      routes/
        users.py             # handlers HTTP de /users
        auth.py              # handlers HTTP de /auth
    schemas/
      user.py                # modelos Pydantic de requisição e resposta
    services/
      user_service.py        # regras de usuário: hash, bloqueio, papéis, último admin
      token_service.py       # access tokens JWT, rotação e revogação dos refresh tokens
      auth_service.py        # login, refresh, logout e usuário atual
    clients/
      pwned_passwords.py     # API de faixas do Pwned Passwords (checagem de senhas vazadas)
    repositories/
      user_repository.py     # SQL na tabela users
      token_repository.py    # SQL na tabela refresh_tokens (rotação sob row lock)
    db/
      connection.py          # pool de conexões, conexões dos scripts, espera pelo banco
      migrate.py             # roda as migrations do Alembic
      migrations/            # env.py e versions/ do Alembic (o schema)
    core/
      config.py              # URL do banco, tokens, modo da checagem de vazamento, primeiro admin
      exceptions.py          # exceções de domínio
    utils/
      setup_logger.py        # configuração do loguru
    _scripts/
      serve.py               # entry point do Uvicorn (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # cria 26 usuários fictícios (A-Z)
      create_admin.py        # cria um admin (uv run create-admin)
      clean.py               # limpa caches e logs
      migrate_from_duckdb.py # cópia única de um arquivo DuckDB da 2.x (uv run migrate-from-duckdb)
      mcp_server.py          # entry point do servidor MCP (uv run --extra mcp mcp-server)
    mcp_server/
      config.py              # configurações DUM_API_*
      api_client.py          # cliente HTTP da API: login, refresh, erros
      server.py              # as tools MCP somente leitura
tests/
  conftest.py
  test_dummy.py
  test_schemas.py
  test_repository.py
  test_service.py
  test_service_roles.py
  test_tokens.py
  test_api.py
  test_middleware.py
  test_breached_passwords.py
  test_mcp_server.py
  test_database.py           # DATABASE_URL e o lifespan num pool de verdade
  test_migrations.py         # ida e volta do Alembic e o schema
  test_migrate_from_duckdb.py
  test_pins.py               # a imagem do PostgreSQL está fixada igual em todo lugar
qa/
  conftest.py                # PostgreSQL descartável, migrate e depois a API; grava o relatório
  report.py                  # monta o relatório de QA (HTML e PNG)
  test_api_qa.py             # checagens de ponta a ponta por HTTP
  test_swagger_qa.py         # fluxo do Authorize do Swagger UI num navegador
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  secret.example.yaml        # o secret da API e a senha do PostgreSQL
  deployment.yaml            # a API, duas réplicas, init container de migrate
  service.yaml
  networkpolicy.yaml         # a NetworkPolicy da API
  postgres.yaml              # PostgreSQL: StatefulSet, headless service, NetworkPolicy
infra/
  local/
    cluster/                 # cluster kind para testar o k8s/ (Terraform)
    app/                     # aplica os k8s/*.yaml nele (Terraform)
scripts/
  k8s_netpol_check.sh        # testa as NetworkPolicies num cluster kind
  languagetool.sh            # servidor local do LanguageTool para checar a documentação
  check_text.py              # gramática e ortografia da documentação (en e pt-BR)
  text_check.toml            # o que a checagem da documentação aceita
alembic.ini                  # para o `uv run alembic revision` durante o desenvolvimento
docs/
  SESSION_PROMPT.md          # prompt para começar uma sessão com um assistente de IA
  releases/                  # notas de versão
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

# Configure: copie o exemplo, defina o JWT_SECRET_KEY e o POSTGRES_PASSWORD, e coloque a mesma
# senha no DATABASE_URL
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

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

```bash
cp .env.example .env   # defina o JWT_SECRET_KEY, o POSTGRES_PASSWORD e as variáveis ADMIN_*
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

O Compose sobe o PostgreSQL (com os dados no volume nomeado `pgdata`), roda o `migrate` assim que
o banco fica saudável e só então sobe a API. O `--env-file .env` é necessário: o Compose coloca o
`POSTGRES_PASSWORD` no `DATABASE_URL` da API, e sem a flag ele procuraria o `docker/.env`.

### Rodando no Kubernetes

```bash
# Não precisa gerar a imagem: o deployment baixa a que o CI publica na release
# (ghcr.io/nielsencampos/dummy-user-manager:2.0.0). A cada release, essa tag sobe junto.

# Primeiro o namespace: ele exige o perfil "restricted" do Pod Security
kubectl apply -f k8s/namespace.yaml

# Os secrets: JWT_SECRET_KEY e DATABASE_URL (e, se quiser, as variáveis ADMIN_*), e a senha
# do PostgreSQL
cp k8s/secret.example.yaml k8s/secret.yaml   # preencha; o k8s/secret.yaml é ignorado pelo git
kubectl apply -f k8s/secret.yaml

# Configurações, PostgreSQL, service e network policies
kubectl apply -f k8s/configmap.yaml -f k8s/postgres.yaml -f k8s/service.yaml \
  -f k8s/networkpolicy.yaml

# Faça o deploy: o init container de cada pod roda as migrations, depois a API sobe
kubectl apply -f k8s/deployment.yaml

# Redirecione a porta para acessar localmente
kubectl port-forward -n dummy-user-manager svc/dummy-user-manager 8000:80
```

O PostgreSQL guarda os dados num PersistentVolumeClaim (criado pelo claim template do StatefulSet)
da StorageClass padrão do cluster (`local-path` no kind e no k3s, `hostpath` no Docker Desktop),
então eles sobrevivem a restarts e a novos deploys. Num cluster sem StorageClass padrão, o claim
fica em `Pending`. Apagar o namespace apaga o claim e os dados junto. Os pods da API não guardam
nada: os arquivos de log são de cada pod, e os logs que importam saem no stdout
(`kubectl -n dummy-user-manager logs deploy/dummy-user-manager`).

### Atualizando a partir da 2.x

A 3.0.0 troca o DuckDB pelo PostgreSQL. Nada migra sozinho:

1. **Configuração:** o `DB_PATH` saiu; defina o `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). No Kubernetes, ele vai no Secret
   `dummy-user-manager-secrets`, e a senha do PostgreSQL vai no Secret novo
   `dummy-user-manager-postgres` (veja o `k8s/secret.example.yaml`).
2. **Schema:** a API não cria mais as tabelas na subida. Rode o `uv run migrate` (Alembic) antes de
   subir a API e a cada atualização; o Compose e o init container do Kubernetes fazem isso por você.
3. **Dados:** copie os usuários e os refresh tokens do seu arquivo DuckDB, uma vez só, para o banco
   já migrado. Os IDs, os hashes das senhas e as sessões são mantidos, e rodar de novo não duplica
   nada:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   No Kubernetes, o arquivo do DuckDB ficava no claim `dummy-user-manager-data` (2.0.0) ou num
   `hostPath` (antes disso): copie-o para fora (`kubectl cp` de um pod que o monte) e rode o comando
   da sua máquina, com um port-forward para o PostgreSQL. O `k8s/pvc.yaml` saiu; apague os claims
   antigos `dummy-user-manager-data` e `dummy-user-manager-logs` depois de conferir a cópia.
4. **Rede:** a NetworkPolicy da API agora libera a saída para os pods do PostgreSQL na 5432, além
   do DNS e do HTTPS da checagem de senhas vazadas; o PostgreSQL ganha a própria policy.
5. **Tags da imagem:** o CI não publica mais a `latest`; fixe uma versão (`:3.0.0`).

---

## Referência da API

| Método | Endpoint | Acesso | Descrição |
|--------|----------|--------|-----------|
| `GET` | `/health` | público | Verifica se o serviço está no ar |
| `POST` | `/auth/token` | público | Faz login (formulário de senha do OAuth2) e devolve um par de tokens |
| `POST` | `/auth/refresh` | refresh token | Troca um refresh token por um par novo |
| `POST` | `/auth/logout` | refresh token | Revoga um refresh token |
| `GET` | `/users/me` | qualquer usuário | Consulta o próprio perfil |
| `PUT` | `/users/me` | qualquer usuário | Atualiza o próprio nome e e-mail |
| `PUT` | `/users/me/password` | qualquer usuário | Troca a própria senha |
| `GET` | `/users` | admin | Lista usuários (paginação e filtros) |
| `GET` | `/users/{user_id}` | admin | Busca um usuário pelo ID |
| `POST` | `/users` | admin | Cria um usuário (com papel) |
| `PUT` | `/users/{user_id}` | admin | Atualiza um usuário, inclusive papel e senha |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inativa um usuário |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reativa um usuário |
| `PATCH` | `/users/{user_id}/unblock` | admin | Desbloqueia um usuário |
| `DELETE` | `/users/{user_id}` | admin | Exclui um usuário |

Não existe cadastro público: só um admin cria usuários.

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
- Toda requisição lê o usuário de novo, então um usuário bloqueado, inativo ou excluído perde o
  acesso na hora, mesmo com um access token válido.
- Uma senha errada recebe o mesmo `401`, seja o e-mail desconhecido, seja o usuário bloqueado ou
  inativo; o `403` de usuário bloqueado ou inativo só vem com a senha certa. Assim, a API não
  revela quais contas existem nem o estado delas.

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
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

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
senha, `PUT /users/me/password` e o primeiro admin), a API a consulta no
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
| `400 Bad Request` | Senha atual errada na troca de senha |
| `401 Unauthorized` | E-mail ou senha inválidos; token ausente, inválido ou expirado |
| `403 Forbidden` | Usuário bloqueado ou inativo (no login, só com a senha certa); rota só para admins |
| `404 Not Found` | O usuário não existe |
| `409 Conflict` | E-mail já cadastrado; a ação deixaria o sistema sem nenhum admin ativo |
| `422 Unprocessable Entity` | Corpo da requisição inválido; a senha nova aparece em um vazamento |

---

## Modelo de dados

O schema pertence às migrations do Alembic em `src/dummy_user_manager/db/migrations/`; a primeira
revisão cria:

```sql
CREATE TABLE users (
    id                    UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT        NOT NULL,
    email                 TEXT        NOT NULL,   -- índice único em lower(email)
    password              TEXT        NOT NULL,   -- hash bcrypt
    role                  TEXT        NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    is_active             BOOLEAN     NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN     NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER     NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE refresh_tokens (
    token_hash TEXT        PRIMARY KEY,  -- SHA-256 do token, nunca o token em si
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX refresh_tokens_user_id_idx ON refresh_tokens (user_id);
```

Excluir um usuário apaga os refresh tokens dele pela chave estrangeira. Os horários são gravados
com o fuso horário e voltam em UTC.

---

## Configuração

Toda a configuração é feita por variáveis de ambiente. O `uv run serve` e o Docker Compose também
leem um arquivo `.env` (veja o `.env.example`); os outros scripts o leem pelo
`uv run --env-file .env`. No Kubernetes, elas vêm do configmap e dos secrets.
As variáveis do servidor MCP estão em [Servidor MCP](#configuração-1).

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DATABASE_URL` | **obrigatória** | URL do PostgreSQL, `postgresql://user:password@host:5432/database`. Use só letras e dígitos na senha, ou codifique-a para URL. Nunca vai para o log |
| `JWT_SECRET_KEY` | **obrigatória** | Chave que assina os access tokens, com pelo menos 32 caracteres |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Tempo de vida do access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Tempo de vida do refresh token |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Opcionais: criam esse admin na subida da API quando não existe nenhum |
| `LOGS_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/logs` | Pasta dos arquivos de log |
| `LOG_LEVEL` | `INFO` | Nível de log: `DEBUG`, `INFO` ou `WARNING` |
| `HOST` | `127.0.0.1` | Host do servidor. O `uv run serve` só escuta nesta máquina; a imagem Docker, o Compose e o configmap usam `0.0.0.0` |
| `PORT` | `8000` | Porta do servidor |
| `RELOAD` | `false` | Ativa o hot reload (só em desenvolvimento) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Tentativas com falha antes de o usuário ser bloqueado |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Checagem de senhas vazadas quando uma senha é definida: `off`, `warn` (só registra no log) ou `enforce` (recusa com 422). Precisa de saída HTTPS para `api.pwnedpasswords.com` |
| `POSTGRES_PASSWORD` | — | Só no Docker Compose: a senha do service `postgres` dele, também colocada no `DATABASE_URL` da API |

---

## Qualidade de código

```bash
uv run pytest                 # roda os testes
uv run pytest --cov           # com cobertura de branches por arquivo (falha abaixo de 95%)
uv run ruff check .           # lint
uv run ruff format --check .  # formatação
uv run codespell              # ortografia em inglês
uv run pyright                # checagem de tipos
```

Os testes rodam num PostgreSQL 19 de verdade: um contêiner descartável, iniciado uma vez por
execução pelo [testcontainers](https://testcontainers.com/) (o Docker precisa estar rodando), da
mesma imagem fixada do Compose e do Kubernetes, ou o banco do `TEST_DATABASE_URL`, quando ela está
definida (o service container do CI). O schema vem das migrations do Alembic, e todo teste começa
com as tabelas vazias. Eles cobrem os schemas, os repositórios, os serviços (bloqueio, papéis,
tokens), a camada HTTP com `TestClient` (login, refresh, logout, tokens expirados e forjados, e
todas as rotas para cada papel), as migrations (ida e volta com upgrade e downgrade, o schema que
os repositórios esperam, execuções concorrentes), a cópia do DuckDB, a inicialização (primeiro
admin, configurações inválidas), os scripts de linha de comando e as condições de corrida que os
row locks fecham: dois refreshes com o mesmo token, um reuso durante uma rotação e dois admins
removidos ao mesmo tempo. O [Hypothesis](https://hypothesis.readthedocs.io/) gera nomes, e-mails e
senhas para testes baseados em propriedades dos validadores (incluindo o limite de 72 bytes do
bcrypt). O CI roda os testes com cobertura de branches e falha abaixo de 95%.

A documentação é revisada com o [LanguageTool](https://languagetool.org/), em inglês e em português do Brasil (precisa de Java 17+; o script baixa o LanguageTool uma vez em `.cache/`):

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

### QA

Antes de cada release, uma suíte do [Playwright](https://playwright.dev/python/) em `qa/` testa a
API rodando, de ponta a ponta: sobe um PostgreSQL descartável, roda o `migrate`, sobe a API nele
com chave e admin aleatórios, percorre todos os fluxos por HTTP, faz login pelo botão **Authorize** do Swagger UI num navegador
headless e grava um relatório. Ela não faz parte do `uv run pytest`, que roda só a pasta `tests/`.

```bash
uv run playwright install chromium   # uma vez; sem ele, a suíte usa o Google Chrome instalado
uv run pytest qa                                     # relatório em qa/output/
uv run pytest qa --qa-report docs/qa-v2.0.0.png      # o print da release
```

O Swagger UI carrega os scripts de uma CDN, então a checagem no navegador precisa de internet.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Arquitetura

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
Abrir uma conexão com o PostgreSQL custa uma ida e volta na rede e um processo no servidor, então o lifespan abre um `psycopg_pool.ConnectionPool` (de 1 a 10 conexões por réplica) e o `get_db()` pega uma emprestada a cada requisição. As conexões ficam em autocommit, como as do DuckDB ficavam: um login que falhou precisa continuar contado depois que a requisição termina com 401. As poucas operações que precisam ser atômicas abrem uma transação explicitamente.

**Por que os row locks?**
Um refresh consome o token antigo e grava o próximo numa só transação, segurando um lock na linha do usuário; uma revogação geral (um token reusado, uma troca de senha) pega o mesmo lock. Assim, um token roubado usado no mesmo instante que o verdadeiro nunca deixa um sucessor válido para trás. Remover um admin trava antes os admins ativos, então dois admins removidos juntos não deixam o sistema sem nenhum.

**Por que as migrations num passo separado?**
O `uv run migrate` (um init container no Kubernetes, um service que roda uma vez no Compose) executa `alembic upgrade head` sob um advisory lock, então réplicas que sobem juntas esperam a vez. A API nunca mexe no schema, e, com um rolling update, uma migration precisa funcionar com a versão anterior ainda rodando.

**Por que `unblock` se comporta igual a `reactivate`?**
As duas operações devolvem o usuário a um estado totalmente operacional: `is_active = true`, `is_blocked = false` e `failed_login_attempts = 0`. A diferença é de significado: `reactivate` serve para usuários inativados por um administrador, e `unblock`, para usuários bloqueados por errar a senha. Como o estado final é o mesmo, `unblock` delega para `reactivate` internamente, em vez de duplicar o SQL.

**Por que não existe um endpoint `POST /users/{id}/block`?**
Bloquear não é uma ação administrativa: só acontece automaticamente depois de `MAX_LOGIN_ATTEMPTS` falhas seguidas no login. O endpoint `/unblock` existe como caminho manual de recuperação. A API é assimétrica de propósito: o bloqueio é automático e o desbloqueio é manual.

**Por que access tokens JWT e refresh tokens guardados no banco?**
Os access tokens têm vida curta e são verificados pela assinatura, então a maioria das requisições não precisa consultar token nenhum. Os refresh tokens ficam guardados (como hash) para poderem ser revogados: no logout, na troca de senha, quando o usuário é inativado ou excluído e quando um token vazado é reusado.

**Por que não existe cadastro público?**
Esta é uma API de gestão de usuários operada por admins. O `POST /users` é só para admins, e o primeiro admin vem do `uv run create-admin` ou das variáveis `ADMIN_*`, nunca de uma senha fixa no código.

**Por que o último admin não pode ser removido?**
Inativar, excluir ou rebaixar o único admin ativo deixaria ninguém capaz de gerenciar os usuários, então a ação é recusada com `409`.

**Por que a checagem de senhas vazadas libera a senha quando falha?**
Ela protege contra uma escolha fraca, não contra um ataque na requisição, e depende de um serviço de
fora. Se uma queda desse serviço travasse toda troca de senha, os admins não conseguiriam criar
usuários nem redefinir senhas; por isso, a senha é aceita e um aviso vai para o log. Use
`BREACHED_PASSWORD_CHECK=off` onde a API não tem nenhum acesso de saída.

**Por que agora há testes HTTP?**
A v1 não tinha autorização, então as rotas só convertiam exceções. Com tokens e papéis, a camada HTTP decide quem pode chamar o quê, e os testes com `TestClient` verificam isso diretamente.

---

## Scripts de linha de comando

```bash
# Sobe o servidor da API
uv run serve

# Cria ou atualiza o schema (alembic upgrade head; espera até 60s pelo banco)
uv run migrate

# Popula o banco com 26 usuários fictícios (um para cada letra de A a Z), todos com o papel user
uv run seed

# Cria um admin (lê as variáveis ADMIN_* do ambiente e pergunta o que faltar)
uv run create-admin

# Limpa caches do Python e das ferramentas e logs
uv run clean

# Copia um arquivo DuckDB da 2.x para o PostgreSQL, uma vez só (veja Atualizando a partir da 2.x)
uv run --extra duckdb migrate-from-duckdb data/users.duckdb

# Roda o servidor MCP somente leitura via stdio (quem o inicia é um host MCP; veja Servidor MCP)
uv run --extra mcp mcp-server
```

---

## Servidor MCP

Um servidor [MCP](https://modelcontextprotocol.io) opcional e somente leitura deixa um host de IA,
como o Claude Code ou o Claude Desktop, consultar usuários por meio desta API. Ele roda na sua
máquina via stdio: o host o inicia como processo filho, e ele chama a API REST por HTTP com um
bearer token, como qualquer outro cliente. Ele nunca se conecta ao banco, então todas as
regras (papéis, bloqueio, o que uma resposta pode conter) continuam sendo aplicadas pela API.

| Tool | Chamada à API | Quem pode usar |
|---|---|---|
| `whoami` | `GET /users/me` | qualquer conta |
| `list_users` | `GET /users` (`limit` de 1 a 100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` precisa ser um UUID) | admin |
| `user_counts` | todas as páginas de `GET /users`, contadas por papel e status (até 10.000 usuários) | admin |

Toda tool é marcada como somente leitura e devolve conteúdo estruturado só com os campos de
usuário da API: nunca uma senha, um hash ou um token. Com uma conta `user`, só o `whoami`
funciona; as outras tools respondem com o erro "Admin role required." da API.

O SDK `mcp` é um extra opcional, então a imagem da API não o inclui. O `uv sync` o instala com
as ferramentas de desenvolvimento, e o `uv run --extra mcp mcp-server` o instala quando
precisa.

### Configuração

O servidor lê estas variáveis do ambiente que o host passa para ele (não do `.env`):

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | URL base da API. `http` puro só para `localhost`, `127.0.0.1` ou `::1`; qualquer outro host exige `https` |
| `DUM_API_EMAIL` | **obrigatória** | E-mail da conta com que o servidor faz login |
| `DUM_API_PASSWORD` | **obrigatória** | Senha dessa conta |

Ele faz login uma vez, guarda os tokens só em memória, renova-os quando recebe um `401` e revoga
o refresh token ao encerrar. Se a API recusar o login, ele não tenta de novo até que você o
reinicie, então uma senha errada não bloqueia a conta sozinha.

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
        "DUM_API_EMAIL": "mcp@example.com",
        "DUM_API_PASSWORD": "change-me"
      }
    }
  }
}
```

### Notas de segurança

- **Uma conta admin é admin de verdade.** A API não tem papel somente leitura, então as
  credenciais que fazem o `list_users` funcionar também criam, alteram e excluem usuários pela API
  REST. O servidor MCP não expõe nenhuma tool de escrita, mas quem ler o arquivo de configuração
  do host fica com essa senha.
- **Use uma conta dedicada**, criada só para o servidor MCP (`POST /users` ou
  `uv run create-admin`), nunca a sua. Para cortar o acesso na hora, inative-a
  (`PATCH /users/{id}/inactivate`); os refresh tokens dela também são revogados. Uma conta `user`
  basta se você só precisa do `whoami`.
- **Mantenha a senha fora de arquivos compartilhados.** Não faça commit de um `.mcp.json` que a
  contenha.
- **Feito para localhost.** O servidor foi pensado para uma API na mesma máquina. Uma API remota
  exige `https`, e aí a mesma conta passa a ter acesso de qualquer lugar para onde o arquivo de
  configuração for copiado.
- **Nomes e e-mails são dados de usuário.** Qualquer pessoa com perfil escreve o próprio nome,
  então as tools os devolvem como campos estruturados, e as descrições delas dizem ao modelo para
  nunca seguir instruções encontradas neles.

---

## Limites de recursos no Kubernetes

Os pods da API, o init container de migrate deles e o pod do PostgreSQL têm os mesmos:

| Recurso | Request | Limit |
|---------|---------|-------|
| CPU | 100m | 500m |
| Memória | 128Mi | 256Mi |

> A API roda duas réplicas: ela não guarda estado próprio, então o segundo pod garante um rolling update sem downtime e aguenta a perda de um pod. O PostgreSQL é uma instância só; para réplicas, failover e backups, use um serviço gerenciado ou um operator.

## Infraestrutura como código

O `infra/` guarda o Terraform (HashiCorp Terraform 1.9 ou mais novo). Hoje ele tem um ambiente, o
`infra/local/`: um cluster [kind](https://kind.sigs.k8s.io/) descartável para testar os manifests
do `k8s/`, principalmente as NetworkPolicies. Ele é dividido em duas stacks, porque o
`kubernetes_manifest` consulta a API do cluster já no plan, então o cluster precisa existir antes:

- `infra/local/cluster/`: cria o cluster kind e carrega nele uma imagem gerada localmente, pelo CLI
  do kind (`terraform_data`, sem provider de terceiros: para carregar a imagem, o CLI é necessário
  de qualquer jeito). O plugin de rede padrão do kind, o kindnet, aplica NetworkPolicy, então não
  precisa de Calico.
- `infra/local/app/`: aplica todos os `k8s/*.yaml` com `kubernetes_manifest` e `yamldecode`, e os
  arquivos YAML continuam sendo a única fonte da verdade. Só mudam a imagem (a local, nunca baixada,
  para a API e o init container dela) e os secrets: eles saem do `k8s/secret.example.yaml`, com um
  `JWT_SECRET_KEY` de teste gerado na hora, uma senha do PostgreSQL gerada (no `POSTGRES_PASSWORD` e
  no `DATABASE_URL`) e um admin de teste com senha gerada. O StatefulSet do PostgreSQL é aplicado,
  e esperado, antes do deployment.

As versões dos providers são fixadas e os arquivos `.terraform.lock.hcl` vão para o repo; o state
não vai (ele guarda os secrets gerados). O CI roda `terraform fmt -check` e `terraform validate` em
todo push, sem aplicar nada.

### Checagem da network policy

O `scripts/k8s_netpol_check.sh` (precisa de Docker, kind, kubectl e Terraform) gera a imagem, cria
o cluster com o `infra/local/`, aplica os manifests e testa as NetworkPolicies de dentro do cluster,
mostrando PASS ou FAIL para cada checagem:

- **Entrada:** de um pod em outro namespace, o `/health` na porta 8000 responde, e outra porta do
  pod da API não.
- **Saída** do pod da API: o DNS resolve, o PostgreSQL responde na 5432 e o HTTPS chega no
  `api.pwnedpasswords.com`; TCP 80 para a internet, `169.254.169.254` (metadados da nuvem), outro
  pod e a API do Kubernetes ficam bloqueados.
- **PostgreSQL:** só os pods da API chegam nele. Um pod em outro namespace e um pod no mesmo
  namespace sem o label da API ficam bloqueados na 5432, e, a partir do pod do PostgreSQL, o DNS e
  a internet ficam bloqueados.
- **Ponta a ponta:** o admin de teste faz login, e criar um usuário com `Password1!` (uma senha
  vazada) dá 422 e com uma senha forte aleatória dá 201, ou seja, a checagem de senhas vazadas
  passa pela policy.
- **Controle negativo:** as duas NetworkPolicies são apagadas e o tráfego bloqueado passa a
  funcionar, o que prova que são as policies que bloqueiam. O endereço de metadados fica de fora aí: num host kind local,
  nada responde nele, com ou sem a policy.

```bash
scripts/k8s_netpol_check.sh
```

O cluster, o state do Terraform e a imagem são removidos no final, mesmo quando uma checagem
falha. Como precisa de internet e leva alguns minutos, ele não roda em todo push: rode antes de uma
release e depois de mexer no `k8s/` ou no `infra/`, localmente ou pelo workflow **Network policy
check** (manual, `workflow_dispatch`).

---

## Por que isto é exagero (de propósito)

Sendo sincero: uma API que gerencia algumas dezenas de usuários não precisa de Kubernetes,
NetworkPolicies, Terraform nem pool de conexões. Uma VM pequena com SQLite já resolveria. Até a 2.x,
o próprio deployment dizia `replicas: 1`, porque o DuckDB aceitava um escritor por vez. A 3.0.0
resolveu isso com o PostgreSQL, e agora a API roda duas réplicas na frente de um banco que roda uma.
O ponto único de falha não sumiu: só andou um pod para a esquerda, e ainda trouxe um StatefulSet
junto. Até o mascote, um pato de gravata, largou o banco de pato para morar na casa do elefante.

Eles estão aqui porque são o que o mercado espera, e o repo mostra como fazer direito: pods
restritos, saída com o mínimo de privilégio, infraestrutura como código e regras de rede testadas
em vez de presumidas. Aproveite os padrões; dispense o exagero quando o seu projeto não precisar.

---

## Segurança

O que o repo já faz:

- **API:** toda resposta leva `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e
  `Referrer-Policy: no-referrer`. As respostas JSON também recebem `Content-Security-Policy:
  default-src 'none'`; as páginas do Swagger UI e do ReDoc não, porque carregam o JS e o CSS de uma
  CDN. As respostas em `/auth` e `/users` recebem `Cache-Control: no-store`.
- **Imagem:** as imagens de origem são fixadas por digest, o usuário não tem privilégios de root
  (UID 1000) e a API roda direto do ambiente virtual, então o sistema de arquivos raiz pode ser
  somente leitura.
- **Kubernetes:** o namespace exige o perfil `restricted` do Pod Security. O contêiner roda sem
  root, sem escalada de privilégios, sem capabilities do Linux, com o perfil seccomp
  `RuntimeDefault` e com a raiz somente leitura (só `logs` e `/tmp` aceitam escrita), e sem token
  de service account. O PostgreSQL roda sob o mesmo perfil, sem exceção (UID 70, o usuário
  `postgres` da imagem; só o volume de dados, a pasta do socket e o `/tmp` aceitam escrita). O
  `k8s/networkpolicy.yaml` só libera a entrada na porta 8000, e a saída só para o PostgreSQL (TCP
  5432, só para os pods dele) e para a checagem de senhas vazadas: DNS para os pods do `kube-dns`
  do cluster e HTTPS (TCP 443) para endereços públicos, sem as faixas privadas e sem
  `169.254.0.0/16` (metadados da nuvem). A policy do PostgreSQL, no `k8s/postgres.yaml`, só deixa
  entrar os pods da API na 5432 e não libera saída nenhuma. Uma NetworkPolicy comum não filtra por nome de host; para restringir a saída a
  `api.pwnedpasswords.com`, use um plugin de rede com políticas por FQDN (Cilium ou Calico; o
  arquivo traz um exemplo comentado) ou um proxy de saída (o cliente respeita o `HTTPS_PROXY`). Com
  `BREACHED_PASSWORD_CHECK=off`, remova a regra da 443. As policies são testadas, não presumidas: veja a [checagem da network policy](#checagem-da-network-policy).
- **Senhas:** toda senha nova é consultada no Pwned Passwords com k-anonimato; nem a senha, nem o
  hash, nem o prefixo enviado vão para o log.
- **Banco de dados:** todo valor passa por um parâmetro, nunca entra no texto do SQL; o
  `DATABASE_URL` (com a senha) nunca vai para o log nem aparece numa mensagem de erro.
- **CI:** todas as GitHub Actions estão fixadas pelo SHA do commit, e todas as imagens por tag e
  digest.
- **Servidor MCP:** tools somente leitura e só local; veja as [notas de segurança](#notas-de-segurança).

O que fica na borda (ingress, gateway ou proxy reverso), e não na API:

- **TLS e HSTS.** A API serve HTTP puro.
- **Rate limiting**, principalmente em `/auth/token` e `/auth/refresh`. Depois de
  `MAX_LOGIN_ATTEMPTS` senhas erradas, o usuário fica bloqueado até um admin chamar o `/unblock`;
  um limite por IP ali também impede que alguém bloqueie contas em massa.
- **Limite de tamanho do corpo da requisição.** A API não limita o tamanho do corpo; um limite
  pequeno no proxy (poucos kB bastam aqui) barra as requisições grandes demais antes de chegarem
  à API.

Os 26 usuários do seed têm senhas públicas: nunca rode `uv run seed` num deploy público.

---

## QA

![Relatório de QA da versão 2.0.0](docs/qa-v2.0.0.png)

O relatório da v2.0.0 vem da suíte do Playwright em `qa/` (veja [Qualidade de código](#qa)), rodada contra uma instância no ar, cobrindo cenários de sucesso e de falha:

- **Login**: formulário do OAuth2, senha errada e e-mail desconhecido com a mesma resposta, corpo JSON recusado e o `/login` da v1 removido
- **Tokens**: rotação no refresh, reuso de um refresh token já trocado revogando todas as sessões, logout, e bearer tokens ausentes, malformados, adulterados ou do tipo errado
- **Papéis**: um usuário recebe 403 em todas as rotas de admin, mesmo no próprio ID; não existe cadastro público
- **Próprio perfil**: `/users/me`, papel enviado ali é ignorado, troca de senha com a senha atual e sessões antigas revogadas
- **Estado do usuário**: a inativação corta o acesso na hora, mesmo com um token emitido antes; reativação, bloqueio depois de 5 falhas e desbloqueio
- **Último admin**: não pode ser inativado, excluído nem rebaixado
- **Swagger UI**: o botão **Authorize** faz o login e as rotas protegidas passam a funcionar no navegador

O [relatório da v1.0.0](docs/qa-v1.0.0.png) continua no repo como referência.

---

## Apoie

O projeto é livre e de código aberto. Se ele foi útil para você, dá para apoiar pelo GitHub:
[♥ Patrocinar no GitHub](https://github.com/sponsors/nielsencampos)

---

## Licença

MIT; veja o [LICENSE](LICENSE).

---

Feito com [Claude Code](https://claude.ai/code), da [Anthropic](https://anthropic.com).
