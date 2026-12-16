# Como contribuir

[English](CONTRIBUTING.md) · **Português (Brasil)** · [Español (Latinoamérica)](CONTRIBUTING.es-419.md)

Obrigado pelo interesse em contribuir com este projeto!

## Primeiros passos

1. Faça um fork do repositório
2. Clone o seu fork:
   ```bash
   git clone https://github.com/<seu-usuario>/dummy-user-manager.git
   cd dummy-user-manager
   ```
3. Instale o [uv](https://docs.astral.sh/uv/) e sincronize as dependências:
   ```bash
   uv sync
   ```
4. Instale os hooks de pre-commit, uma única vez:
   ```bash
   uv run pre-commit install
   ```
5. Suba o PostgreSQL e a API, com 26 usuários fictícios se quiser:
   ```bash
   cp .env.example .env   # defina o JWT_SECRET_KEY e o POSTGRES_PASSWORD
   docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
   uv run --env-file .env migrate
   uv run --env-file .env seed   # opcional
   uv run serve
   ```
   Veja o [README](README.pt-BR.md) para Docker, Kubernetes e a referência completa da API.

## Trabalhando com um assistente de IA

Se você usa um assistente de programação com IA (Claude Code ou outro), cole o bloco do
[docs/SESSION_PROMPT.pt-BR.md](docs/SESSION_PROMPT.pt-BR.md) no começo de cada sessão. Ele
pergunta em que idioma você quer conversar, confere o estado real do repo e lista as regras mais
fáceis de quebrar. O [CLAUDE.md](CLAUDE.md) reúne as regras do projeto que o assistente segue.
Para revisões, as skills `ponytail-review` e `ponytail-audit`, em `.claude/skills/`, estão
ajustadas para este serviço.

## Fazendo mudanças

- Crie uma branch a partir da `main` para a sua mudança e mantenha cada commit focado numa
  única mudança lógica.
- Respeite as camadas: as rotas cuidam do HTTP e convertem exceções de domínio em status codes,
  os serviços guardam as regras de negócio e os repositórios rodam o SQL. O
  [CLAUDE.md](CLAUDE.md) lista as convenções de código.
- Rode as checagens antes de abrir um pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest
  ```
  Os hooks de pre-commit rodam o codespell (ortografia em inglês), o Ruff (lint e formatação), o
  Pyright e checagens básicas dos arquivos a cada commit. O CI roda as mesmas checagens.
- Os testes rodam num PostgreSQL e num MySQL descartáveis que o testcontainers sobe (o Docker precisa
  estar rodando; `--engine postgresql` basta durante o trabalho). Crie ou atualize testes em `tests/` para qualquer mudança nos schemas, no serviço ou
  no repositório. Uma mudança no schema do banco é uma migration nova do Alembic
  (`uv run --env-file .env alembic revision -m "..."`), nunca a edição de uma já lançada.
- Antes de uma release, rode a suíte de QA do Playwright contra a API no ar (`uv run pytest qa`;
  veja a seção de QA do README).
- Nenhum banco vai para o repositório. Localmente, suba o PostgreSQL com o Docker Compose,
  depois rode `uv run --env-file .env migrate` e, para ter dados fictícios,
  `uv run --env-file .env seed`.
- A documentação é trilíngue: `README.md` em inglês, `README.pt-BR.md` em português do Brasil e
  `README.es-419.md` em espanhol latino-americano, e o mesmo vale para CONTRIBUTING,
  CODE_OF_CONDUCT, SECURITY e o prompt de sessão. Mude as três versões no mesmo pull request.
- Se criar, renomear ou apagar um arquivo, mude a frase dele em `scripts/tree.toml`, nas três línguas, e escreva de novo o
  [mapa do projeto](docs/tree.pt-BR.md): `git add` no arquivo, depois `uv run python scripts/project_tree.py`.
- Se mudar qualquer documento, confira o texto com o LanguageTool nos três idiomas (precisa de
  Java 17+; o script baixa o LanguageTool uma vez em `.cache/`) e os links, as âncoras e a
  estrutura das traduções com o `check_docs.py`:
  ```bash
  scripts/languagetool.sh --background && uv run python scripts/check_text.py
  uv run python scripts/check_docs.py
  ```
  O CI também roda as duas checagens. Se o LanguageTool apontar algo que não é erro de verdade, como o nome de
  um produto, libere o termo no `scripts/text_check.toml` com um comentário.

## Enviando um pull request

1. Faça push da sua branch e abra um pull request contra a `main`.
2. Preencha o template do pull request: o que mudou, o motivo e como você testou.
3. O CI (lint, formatação, ortografia, checagem de tipos, testes e as checagens da documentação)
   precisa passar antes do merge.

## Relatando bugs ou sugerindo funcionalidades

Use os templates de issue (Bug report ou Feature request) ao abrir uma issue. Para problemas de
segurança, siga o [SECURITY.pt-BR.md](SECURITY.pt-BR.md) em vez de abrir uma issue pública.
