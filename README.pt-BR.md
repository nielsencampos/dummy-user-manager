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
- **Autenticação**: endpoint de login que conta as tentativas que falharam e bloqueia o usuário depois de N falhas seguidas
- **Reativação e desbloqueio**: endpoints próprios para recuperar usuários inativados por um administrador ou bloqueados no login
- **Paginação e filtros**: listagem com limit/offset e filtros opcionais por nome, e-mail e status
- **Validação de entrada e tratamento de erros**: 409 (conflito), 422 (validação), 401 (não autorizado), 403 (proibido) e 404 (não encontrado), todos cobertos
- **Logs estruturados**: loguru com rotação de arquivos por data e hora e nível configurável por variável de ambiente
- **Swagger UI**: documentação interativa da API em `/docs`, sem configuração extra
- **Docker**: `Dockerfile` e `docker-compose.yml` prontos para usar
- **Manifestos Kubernetes**: namespace, configmap, deployment com volumes `hostPath` e service
- **CI/CD**: pipeline no GitHub Actions com lint, formatação, ortografia, checagem de tipos, testes, revisão gramatical da documentação e push da imagem para o GHCR
- **Hooks de pre-commit**: codespell, ruff, pyright e checagens básicas dos arquivos
- **Documentação bilíngue**: em inglês e em português do Brasil, revisada com o LanguageTool
- **Scripts de linha de comando**: `uv run serve`, `uv run seed` e `uv run clean`, registrados como entry points do projeto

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
| Logs | loguru |
| Testes | pytest |
| Lint | ruff |
| Checagem de tipos | pyright |
| Contêineres | Docker + Kubernetes |

---

## Estrutura do projeto

```
src/
  dummy_user_manager/
    main.py                  # app FastAPI, lifespan e registro dos routers
    api/
      routes/
        users.py             # handlers HTTP de /users
        auth.py              # handlers HTTP de /login
    schemas/
      user.py                # modelos Pydantic de requisição e resposta
    services/
      user_service.py        # regras de negócio
    repositories/
      user_repository.py     # consultas ao DuckDB
    db/
      connection.py          # conexão e criação do schema
    core/
      exceptions.py          # exceções de domínio
    utils/
      setup_logger.py        # configuração do loguru
    _scripts/
      serve.py               # entry point do Uvicorn (uv run serve)
      seed.py                # cria 26 usuários fictícios (A-Z)
      clean.py               # limpa caches, logs e arquivos WAL
tests/
  conftest.py
  test_dummy.py
  test_schemas.py
  test_repository.py
  test_service.py
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  deployment.yaml
  service.yaml
scripts/
  languagetool.sh            # servidor local do LanguageTool para checar a documentação
  check_text.py              # gramática e ortografia da documentação (en e pt-BR)
  text_check.toml            # o que a checagem da documentação aceita
docs/
  SESSION_PROMPT.md          # prompt para começar uma sessão com um assistente de IA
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

# Suba a API
uv run serve

# Crie 26 usuários fictícios (opcional)
uv run seed
```

A API fica disponível em `http://localhost:8000`.
A documentação interativa (Swagger UI) fica em `http://localhost:8000/docs`.

### Rodando com Docker

```bash
docker-compose -f docker/docker-compose.yml up --build
```

### Rodando no Kubernetes

```bash
# Gere e publique a imagem
docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .
docker push ghcr.io/nielsencampos/dummy-user-manager:latest

# Aplique os manifestos estáticos
kubectl apply -f k8s/namespace.yaml -f k8s/configmap.yaml -f k8s/service.yaml
```

O `deployment.yaml` usa `${LOCAL_PATH}` nos volumes `hostPath`. Substitua o valor antes de aplicar:

**Windows (PowerShell):**

> O Docker Desktop expõe os discos do Windows dentro do nó do k8s em `/run/desktop/mnt/host/{drive}/...`.

```powershell
(Get-Content .\k8s\deployment.yaml -Raw) `
  -replace '\$\{LOCAL_PATH\}', '/run/desktop/mnt/host/d/projects/dummy-user-manager' `
  | kubectl apply -f -
```

**Mac / Linux:**

```bash
LOCAL_PATH=$(pwd) envsubst < k8s/deployment.yaml | kubectl apply -f -
```

```bash
# Redirecione a porta para acessar localmente
kubectl port-forward -n dummy-user-manager svc/dummy-user-manager 8000:80
```

---

## Referência da API

| Método | Endpoint | Descrição |
|--------|----------|-----------|
| `GET` | `/health` | Verifica se o serviço está no ar |
| `GET` | `/users` | Lista usuários (paginação e filtros) |
| `GET` | `/users/{user_id}` | Busca um usuário pelo ID |
| `POST` | `/users` | Cria um usuário |
| `PUT` | `/users/{user_id}` | Atualiza um usuário |
| `PATCH` | `/users/{user_id}/inactivate` | Inativa um usuário |
| `PATCH` | `/users/{user_id}/reactivate` | Reativa um usuário |
| `PATCH` | `/users/{user_id}/unblock` | Desbloqueia um usuário |
| `DELETE` | `/users/{user_id}` | Exclui um usuário |
| `POST` | `/login` | Autentica um usuário |

### Criar usuário

```http
POST /users
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "Secret@123"
}
```

**Resposta** `201 Created`

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Alice Silva",
  "email": "alice@example.com",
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
| `password` | De 8 a 32 caracteres, com pelo menos uma letra maiúscula, uma minúscula, um dígito e um caractere especial; guardada como hash bcrypt |

### Respostas de erro

| Status | Situação |
|--------|----------|
| `401 Unauthorized` | E-mail ou senha inválidos |
| `403 Forbidden` | Usuário bloqueado ou inativo |
| `404 Not Found` | O usuário não existe |
| `409 Conflict` | E-mail já cadastrado |
| `422 Unprocessable Entity` | Corpo da requisição inválido |

---

## Modelo de dados

```sql
CREATE TABLE users (
    id                    VARCHAR   PRIMARY KEY,
    name                  VARCHAR   NOT NULL,
    email                 VARCHAR   NOT NULL UNIQUE,
    password              VARCHAR   NOT NULL,
    is_active             BOOLEAN   NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN   NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER   NOT NULL DEFAULT 0,
    created_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

---

## Configuração

Toda a configuração é feita por variáveis de ambiente:

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `DB_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/data/users.duckdb` | Caminho do arquivo DuckDB |
| `LOGS_PATH` | resolvido via `__file__` para `<raiz-do-projeto>/logs` | Pasta dos arquivos de log |
| `LOG_LEVEL` | `INFO` | Nível de log: `DEBUG`, `INFO` ou `WARNING` |
| `HOST` | `0.0.0.0` | Host do servidor |
| `PORT` | `8000` | Porta do servidor |
| `RELOAD` | `false` | Ativa o hot reload (só em desenvolvimento) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Tentativas com falha antes de o usuário ser bloqueado |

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

A documentação é revisada com o [LanguageTool](https://languagetool.org/), em inglês e em português do Brasil (precisa de Java 17+; o script baixa o LanguageTool uma vez em `.cache/`):

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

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
[Route Handler]      ← questões de HTTP, converte exceções de domínio em status codes
    │
    ▼
[UserService]        ← regras de negócio: validação, hash de senha, timestamps
    │
    ▼
[UserRepository]     ← consultas SQL diretas ao DuckDB, retorna dicts simples
    │
    ▼
[DuckDB]             ← banco embutido em um único arquivo
```

Cada camada tem uma única responsabilidade e só conversa com a camada vizinha.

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
O `get_service()` abre uma conexão nova com o DuckDB a cada requisição, em vez de compartilhar uma instância única. Para um serviço de demonstração com uma réplica e poucas escritas, isso basta: o DuckDB lida bem com uma conexão por requisição. Um serviço de produção com mais escritas ganharia com um pool de conexões ou uma conexão compartilhada, mas essa complexidade está fora do escopo.

**Por que `unblock` se comporta igual a `reactivate`?**
As duas operações devolvem o usuário a um estado totalmente operacional: `is_active = true`, `is_blocked = false` e `failed_login_attempts = 0`. A diferença é de significado: `reactivate` serve para usuários inativados por um administrador, e `unblock`, para usuários bloqueados por errar a senha. Como o estado final é o mesmo, `unblock` delega para `reactivate` internamente, em vez de duplicar o SQL.

**Por que não existe um endpoint `POST /users/{id}/block`?**
Bloquear não é uma ação administrativa: só acontece automaticamente depois de `MAX_LOGIN_ATTEMPTS` falhas seguidas no login. O endpoint `/unblock` existe como caminho manual de recuperação. A API é assimétrica de propósito: o bloqueio é automático e o desbloqueio é manual.

**Por que não há testes de integração HTTP?**
As camadas de serviço e de repositório são testadas de forma totalmente isolada, com uma instância do DuckDB em memória. A camada HTTP (handlers das rotas e mapeamento de status codes) é fina por design: só converte exceções de domínio em respostas HTTP, sem nenhuma regra de negócio própria. Testes com `TestClient` repetiriam a cobertura sem trazer confiança a mais para este escopo.

---

## Scripts de linha de comando

```bash
# Sobe o servidor da API
uv run serve

# Popula o banco com 26 usuários fictícios (um para cada letra de A a Z)
uv run seed

# Limpa caches do Python e das ferramentas, logs e arquivos WAL do DuckDB
uv run clean
```

---

## Limites de recursos no Kubernetes

| Recurso | Request | Limit |
|---------|---------|-------|
| CPU | 100m | 500m |
| Memória | 128Mi | 256Mi |

> O deployment roda uma única réplica (`replicas: 1`) porque o DuckDB é um banco embutido em um único arquivo e não aceita escritas concorrentes de vários processos.

---

## QA

![Relatório de QA da versão 1.0.0](docs/qa-v1.0.0.png)

Todos os endpoints foram testados por script contra uma instância rodando, cobrindo cenários de sucesso e de falha:

- **Fluxos válidos**: criar, consultar, atualizar, inativar, reativar, desbloquear e excluir
- **Casos de borda**: e-mail duplicado, IDs inexistentes e atualização com corpo vazio
- **Tratamento de erros**: 409 (conflito), 422 (validação), 401 (não autorizado), 403 (proibido) e 404 (não encontrado)
- **Ciclo da autenticação**: credenciais corretas, senha errada, e-mail desconhecido, usuário inativo, usuário bloqueado e login depois do desbloqueio
- **Bloqueio automático**: 5 falhas seguidas bloqueiam o usuário; a 6ª tentativa, mesmo com as credenciais corretas, ainda retorna 403

---

## Apoie

O projeto é livre e de código aberto. Se ele foi útil para você, dá para apoiar pelo GitHub:
[♥ Patrocinar no GitHub](https://github.com/sponsors/nielsencampos)

---

## Licença

MIT; veja o [LICENSE](LICENSE).

---

Feito com [Claude Code](https://claude.ai/code), da [Anthropic](https://anthropic.com).
