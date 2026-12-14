<p align="center">
  <img src="assets/logo.svg" alt="Logo do Dummy User Manager: um pato amarelo de gravata, cercado de avatares de usuários, ao lado do nome do projeto e das tecnologias que ele usa" width="640">
</p>

# Dummy User Manager

[English](README.md) · **Português (Brasil)**

> Um backend CRUD enxuto e pronto para produção para gerenciar usuários, feito com FastAPI, DuckDB e Python 3.13.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)
[![DuckDB](https://img.shields.io/badge/DuckDB-1.1+-yellow.svg)](https://duckdb.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## O que é isto?

O Dummy User Manager é uma API de gerenciamento de usuários que cobre o essencial de um serviço de backend de verdade: camadas bem definidas, validação de entrada, tratamento de erros, logs estruturados, contêineres e manifestos prontos para Kubernetes. Tudo isso sem o peso de um framework inchado ou de uma arquitetura exagerada.

O projeto é pequeno e fácil de ler de propósito. Cada camada é explícita: as rotas chamam os serviços, os serviços chamam os repositórios e os repositórios falam com o DuckDB. Não há ORM mágico nem abstração escondida.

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
- **Manifestos Kubernetes**: namespace (Pod Security `restricted`), configmap, PersistentVolumeClaims, deployment com hardening, service e NetworkPolicy
- **CI/CD**: pipeline no GitHub Actions com lint, formatação, ortografia, checagem de tipos, testes, revisão gramatical da documentação e push da imagem para o GHCR (`latest` a partir da `main`; a versão e a `latest` a partir das tags `v*`)
- **Hooks de pre-commit**: codespell, ruff, pyright e checagens básicas dos arquivos
- **Documentação bilíngue**: em inglês e em português do Brasil, revisada com o LanguageTool
- **Scripts de linha de comando**: `uv run serve`, `uv run seed`, `uv run create-admin` e `uv run clean`, registrados como entry points do projeto
- **Servidor MCP**: um [servidor MCP](#servidor-mcp) opcional e somente leitura, para o Claude consultar usuários pela API

---

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.13 |
| Gerenciador de pacotes | [uv](https://github.com/astral-sh/uv) |
| Framework web | FastAPI |
| Banco de dados | DuckDB (embutido, arquivo único) |
| Validação | Pydantic v2 |
| Hash de senhas | bcrypt |
| Tokens | PyJWT (HS256) |
| Logs | loguru |
| Testes | pytest |
| Lint | ruff |
| Checagem de tipos | pyright |
| Contêineres | Docker + Kubernetes |
| Infraestrutura como código | Terraform + kind |

---

## Estrutura do projeto

```
src/
  dummy_user_manager/
    main.py                  # app FastAPI, lifespan (checa a config, cria o schema e o primeiro admin)
    api/
      dependencies.py        # conexão por requisição, serviços, usuário atual e guarda de admin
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
      user_repository.py     # consultas ao DuckDB na tabela users
      token_repository.py    # consultas ao DuckDB na tabela refresh_tokens
    db/
      connection.py          # conexão e criação do schema
    core/
      config.py              # tokens, modo da checagem de vazamento e primeiro admin, lidos do ambiente
      exceptions.py          # exceções de domínio
    utils/
      setup_logger.py        # configuração do loguru
    _scripts/
      serve.py               # entry point do Uvicorn (uv run serve)
      seed.py                # cria 26 usuários fictícios (A-Z)
      create_admin.py        # cria um admin (uv run create-admin)
      clean.py               # limpa caches, logs e arquivos WAL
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
qa/
  conftest.py                # sobe a API num banco descartável e grava o relatório
  report.py                  # monta o relatório de QA (HTML e PNG)
  test_api_qa.py             # checagens de ponta a ponta por HTTP
  test_swagger_qa.py         # fluxo do Authorize do Swagger UI num navegador
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  secret.example.yaml
  pvc.yaml
  deployment.yaml
  service.yaml
  networkpolicy.yaml
infra/
  local/
    cluster/                 # cluster kind para testar o k8s/ (Terraform)
    app/                     # aplica os k8s/*.yaml nele (Terraform)
scripts/
  k8s_netpol_check.sh        # testa a NetworkPolicy num cluster kind
  languagetool.sh            # servidor local do LanguageTool para checar a documentação
  check_text.py              # gramática e ortografia da documentação (en e pt-BR)
  text_check.toml            # o que a checagem da documentação aceita
docs/
  SESSION_PROMPT.md          # prompt para começar uma sessão com um assistente de IA
  releases/                  # notas de versão
```

---

## Primeiros passos

### Pré-requisitos

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)

### Rodando localmente

```bash
# Clone e instale
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Configure: copie o exemplo e defina o JWT_SECRET_KEY
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # cole a saída no .env

# Crie o primeiro admin (pede nome, e-mail e senha)
uv run create-admin

# Suba a API
uv run serve

# Crie 26 usuários fictícios (opcional)
uv run seed
```

A API fica disponível em `http://localhost:8000`.
A documentação interativa (Swagger UI) fica em `http://localhost:8000/docs`: clique em
**Authorize** e entre com o e-mail do admin (no campo `username`) e a senha.

A API não sobe sem um `JWT_SECRET_KEY` de pelo menos 32 caracteres. Em vez do
`uv run create-admin`, você pode definir `ADMIN_NAME`, `ADMIN_EMAIL` e `ADMIN_PASSWORD`: o admin é
criado na subida da API quando ainda não existe nenhum.

### Rodando com Docker

```bash
cp .env.example .env   # defina o JWT_SECRET_KEY e as variáveis ADMIN_*
docker-compose -f docker/docker-compose.yml up --build
```

### Rodando no Kubernetes

```bash
# Não precisa gerar a imagem: o deployment baixa a que o CI publica na release
# (ghcr.io/nielsencampos/dummy-user-manager:2.0.0). A cada release, essa tag sobe junto.

# Primeiro o namespace: ele exige o perfil "restricted" do Pod Security
kubectl apply -f k8s/namespace.yaml

# Configurações, armazenamento, service e network policy
kubectl apply -f k8s/configmap.yaml -f k8s/pvc.yaml -f k8s/service.yaml \
  -f k8s/networkpolicy.yaml

# Crie o secret com o JWT_SECRET_KEY (e, se quiser, as variáveis ADMIN_*)
cp k8s/secret.example.yaml k8s/secret.yaml   # preencha; o k8s/secret.yaml é ignorado pelo git
kubectl apply -f k8s/secret.yaml

# Faça o deploy
kubectl apply -f k8s/deployment.yaml

# Redirecione a porta para acessar localmente
kubectl port-forward -n dummy-user-manager svc/dummy-user-manager 8000:80
```

O arquivo do DuckDB e os logs ficam em dois PersistentVolumeClaims da StorageClass padrão do
cluster (`local-path` no kind e no k3s, `hostpath` no Docker Desktop), então sobrevivem a restarts e
a novos deploys. Num cluster sem StorageClass padrão, eles ficam em `Pending`. Os logs também saem
no stdout (`kubectl -n dummy-user-manager logs deploy/dummy-user-manager`). Apagar o namespace apaga
os claims e os dados junto.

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

```sql
CREATE TABLE users (
    id                    VARCHAR   PRIMARY KEY,
    name                  VARCHAR   NOT NULL,
    email                 VARCHAR   NOT NULL UNIQUE,
    password              VARCHAR   NOT NULL,
    role                  VARCHAR   NOT NULL DEFAULT 'user',
    is_active             BOOLEAN   NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN   NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER   NOT NULL DEFAULT 0,
    created_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE refresh_tokens (
    token_hash VARCHAR   PRIMARY KEY,  -- SHA-256 do token, nunca o token em si
    user_id    VARCHAR   NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

Um banco da v1 é atualizado na subida da API: a coluna `role` é criada, com `user` para todos os
usuários que já existem. Não há chave estrangeira entre as tabelas (o DuckDB não faz exclusão em
cascata); o serviço apaga os tokens do usuário antes de apagar o usuário.

---

## Configuração

Toda a configuração é feita por variáveis de ambiente. O `uv run serve` e o Docker Compose também
leem um arquivo `.env` (veja o `.env.example`); no Kubernetes, elas vêm do configmap e do secret.
As variáveis do servidor MCP estão em [Servidor MCP](#configuração-1).

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `JWT_SECRET_KEY` | **obrigatória** | Chave que assina os access tokens, com pelo menos 32 caracteres |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Tempo de vida do access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Tempo de vida do refresh token |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Opcionais: criam esse admin na subida da API quando não existe nenhum |
| `DB_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/data/users.duckdb` | Caminho do arquivo DuckDB |
| `LOGS_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/logs` | Pasta dos arquivos de log |
| `LOG_LEVEL` | `INFO` | Nível de log: `DEBUG`, `INFO` ou `WARNING` |
| `HOST` | `127.0.0.1` | Host do servidor. O `uv run serve` só escuta nesta máquina; a imagem Docker, o Compose e o configmap usam `0.0.0.0` |
| `PORT` | `8000` | Porta do servidor |
| `RELOAD` | `false` | Ativa o hot reload (só em desenvolvimento) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Tentativas com falha antes de o usuário ser bloqueado |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Checagem de senhas vazadas quando uma senha é definida: `off`, `warn` (só registra no log) ou `enforce` (recusa com 422). Precisa de saída HTTPS para `api.pwnedpasswords.com` |

---

## Qualidade de código

```bash
uv run pytest                 # roda os testes
uv run ruff check .           # lint
uv run ruff format --check .  # formatação
uv run codespell              # ortografia em inglês
uv run pyright                # checagem de tipos
```

Os testes usam uma instância do DuckDB em memória: não há I/O em disco nem nada para limpar depois.
Eles cobrem os schemas, o repositório, os serviços (bloqueio, papéis, tokens) e a camada HTTP com
`TestClient` (login, refresh, logout, tokens expirados e forjados, e todas as rotas para cada papel).

A documentação é revisada com o [LanguageTool](https://languagetool.org/), em inglês e em português do Brasil (precisa de Java 17+; o script baixa o LanguageTool uma vez em `.cache/`):

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

### QA

Antes de cada release, uma suíte do [Playwright](https://playwright.dev/python/) em `qa/` testa a
API rodando, de ponta a ponta: sobe a API num banco descartável, com chave e admin aleatórios,
percorre todos os fluxos por HTTP, faz login pelo botão **Authorize** do Swagger UI num navegador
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
[Repositories]       ← consultas SQL diretas ao DuckDB, retornam dicts simples
    │
    ▼
[DuckDB]             ← banco embutido em um único arquivo
```

Cada camada tem uma única responsabilidade e só conversa com a camada vizinha. A única chamada
externa, a checagem de senhas vazadas, passa por um gateway pequeno em `clients/`, que o
`UserService` recebe pela injeção de dependências; assim, os testes o trocam por um transporte
simulado.

### Decisões de design

**Por que DuckDB?**
O DuckDB é um banco analítico embutido que dispensa servidor, pool de conexões e processo separado. Para um serviço de demonstração com uma única tabela e poucas escritas, ele atende muito bem. A contrapartida é não aceitar escritas concorrentes, por isso o deployment no Kubernetes fica travado em `replicas: 1`.

**Por que não usar ORM?**
SQL é expressivo e previsível. Consultas diretas, com o mapeamento das linhas feito a partir de `cursor.description`, deixam a camada de repositório transparente, fácil de testar e livre da mágica de frameworks.

**Por que loguru?**
O loguru tem uma API bem mais simples que o módulo `logging` padrão, aceita saída estruturada e rotação de arquivos com uma única chamada a `logger.add()` e colore a saída no terminal sem configuração extra.

**Por que uv?**
O uv resolve e instala dependências em milissegundos, gera lockfiles reproduzíveis e ainda roda scripts, substituindo pip, virtualenv e alvos de Make com uma só ferramenta.

**Por que uma conexão nova a cada requisição?**
A dependência `get_db()` abre uma conexão nova com o DuckDB a cada requisição, e a fecha depois da resposta, em vez de compartilhar uma instância única. Para um serviço de demonstração com uma réplica e poucas escritas, isso basta: o DuckDB lida bem com uma conexão por requisição. Um serviço de produção com mais escritas ganharia com um pool de conexões ou uma conexão compartilhada, mas essa complexidade está fora do escopo.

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

# Popula o banco com 26 usuários fictícios (um para cada letra de A a Z), todos com o papel user
uv run seed

# Cria um admin (lê as variáveis ADMIN_* do ambiente e pergunta o que faltar)
uv run create-admin

# Limpa caches do Python e das ferramentas, logs e arquivos WAL do DuckDB
uv run clean

# Roda o servidor MCP somente leitura via stdio (quem o inicia é um host MCP; veja Servidor MCP)
uv run --extra mcp mcp-server
```

---

## Servidor MCP

Um servidor [MCP](https://modelcontextprotocol.io) opcional e somente leitura deixa um host de IA,
como o Claude Code ou o Claude Desktop, consultar usuários por meio desta API. Ele roda na sua
máquina via stdio: o host o inicia como processo filho, e ele chama a API REST por HTTP com um
bearer token, como qualquer outro cliente. Ele nunca abre o arquivo do DuckDB, então todas as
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

| Recurso | Request | Limit |
|---------|---------|-------|
| CPU | 100m | 500m |
| Memória | 128Mi | 256Mi |

> O deployment roda uma única réplica (`replicas: 1`) porque o DuckDB é um banco embutido em um único arquivo e não aceita escritas concorrentes de vários processos.

## Infraestrutura como código

O `infra/` guarda o Terraform (HashiCorp Terraform 1.9 ou mais novo). Hoje ele tem um ambiente, o
`infra/local/`: um cluster [kind](https://kind.sigs.k8s.io/) descartável para testar os manifests
do `k8s/`, principalmente a NetworkPolicy. Ele é dividido em duas stacks, porque o
`kubernetes_manifest` consulta a API do cluster já no plan, então o cluster precisa existir antes:

- `infra/local/cluster/`: cria o cluster kind e carrega nele uma imagem gerada localmente, pelo CLI
  do kind (`terraform_data`, sem provider de terceiros: para carregar a imagem, o CLI é necessário
  de qualquer jeito). O plugin de rede padrão do kind, o kindnet, aplica NetworkPolicy, então não
  precisa de Calico.
- `infra/local/app/`: aplica todos os `k8s/*.yaml` com `kubernetes_manifest` e `yamldecode`, e os
  arquivos YAML continuam sendo a única fonte da verdade. Só mudam a imagem (a local, nunca baixada)
  e o secret: ele sai do `k8s/secret.example.yaml`, com um `JWT_SECRET_KEY` de teste gerado na hora
  e um admin de teste com senha gerada.

As versões dos providers são fixadas e os arquivos `.terraform.lock.hcl` vão para o repo; o state
não vai (ele guarda os secrets gerados). O CI roda `terraform fmt -check` e `terraform validate` em
todo push, sem aplicar nada.

### Checagem da network policy

O `scripts/k8s_netpol_check.sh` (precisa de Docker, kind, kubectl e Terraform) gera a imagem, cria
o cluster com o `infra/local/`, aplica os manifests e testa a NetworkPolicy de dentro do cluster,
mostrando PASS ou FAIL para cada checagem:

- **Entrada:** de um pod em outro namespace, o `/health` na porta 8000 responde, e outra porta do
  pod da API não.
- **Saída** do pod da API: o DNS resolve e o HTTPS chega no `api.pwnedpasswords.com`; TCP 80 para
  a internet, `169.254.169.254` (metadados da nuvem), outro pod e a API do Kubernetes ficam
  bloqueados.
- **Ponta a ponta:** o admin de teste faz login, e criar um usuário com `Password1!` (uma senha
  vazada) dá 422 e com uma senha forte aleatória dá 201, ou seja, a checagem de senhas vazadas
  passa pela policy.
- **Controle negativo:** a NetworkPolicy é apagada e o tráfego bloqueado passa a funcionar, o que
  prova que é a policy que bloqueia. O endereço de metadados fica de fora aí: num host kind local,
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

Sendo sincero: uma API de uma réplica só, com banco embutido, não precisa de Kubernetes,
NetworkPolicies nem Terraform. Uma VM pequena, ou um contêiner com um volume, já resolveria. O
próprio deployment diz `replicas: 1`, porque o DuckDB aceita um escritor por vez: um orquestrador
inteiro para manter exatamente um pod de pé tem lá sua ironia.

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
  `RuntimeDefault` e com a raiz somente leitura (só `data`, `logs` e `/tmp` aceitam escrita), e sem
  token de service account. O `k8s/networkpolicy.yaml` só libera a entrada na porta 8000, e a
  saída só para a checagem de senhas vazadas: DNS para os pods do `kube-dns` do cluster e HTTPS (TCP
  443) para endereços públicos, sem as faixas privadas e sem `169.254.0.0/16` (metadados da
  nuvem). Uma NetworkPolicy comum não filtra por nome de host; para restringir a saída a
  `api.pwnedpasswords.com`, use um plugin de rede com políticas por FQDN (Cilium ou Calico; o
  arquivo traz um exemplo comentado) ou um proxy de saída (o cliente respeita o `HTTPS_PROXY`). Com
  `BREACHED_PASSWORD_CHECK=off`, volte para `egress: []` e bloqueie toda a saída. A policy é
  testada, não presumida: veja a [checagem da network policy](#checagem-da-network-policy).
- **Senhas:** toda senha nova é consultada no Pwned Passwords com k-anonimato; nem a senha, nem o
  hash, nem o prefixo enviado vão para o log.
- **CI:** todas as GitHub Actions estão fixadas pelo SHA do commit.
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
