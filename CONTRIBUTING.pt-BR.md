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
   Veja o [README](README.pt-BR.md) para Docker, Kubernetes e as escolhas, e a [referência da API](docs/api-reference.pt-BR.md).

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
- **Há duas APIs, em Python e em Go, e elas dão as mesmas respostas.** Uma mudança de comportamento entra nas duas e no
  contrato, no mesmo pull request. Os passos estão em "The contract", no [CLAUDE.md](CLAUDE.md#the-contract). Se você só conhece uma das duas linguagens, diga: a
  gente faz a outra parte junto.
- Respeite as camadas, nas duas: as rotas cuidam do HTTP e dos status codes,
  os serviços guardam as regras de negócio e os repositórios rodam o SQL. O
  [CLAUDE.md](CLAUDE.md) lista as convenções de código.
- Rode as checagens antes de abrir um pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest

  # se você mudou a API em Go
  scripts/go_test.sh
  (cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
  ```
  Os hooks de pre-commit rodam o codespell (ortografia em inglês), o Ruff (lint e formatação), o
  Pyright e checagens básicas dos arquivos a cada commit. O CI roda as mesmas checagens.
- Os testes rodam num PostgreSQL e num MySQL descartáveis que o testcontainers sobe (o Docker precisa
  estar rodando; `--engine postgresql` basta durante o trabalho). Crie ou atualize testes para qualquer mudança numa regra, no SQL ou em quem pode chamar uma rota. Uma mudança no schema do banco é uma migration nova do Alembic
  (`uv run --env-file .env alembic revision -m "..."`), nunca a edição de uma já lançada.
- Antes de uma release, rode a suíte de QA do Playwright contra a API no ar (`uv run pytest qa`;
  veja [Qualidade](docs/quality.pt-BR.md#qa), que tem todas as checagens).
- Nenhum banco vai para o repositório. Localmente, suba o PostgreSQL com o Docker Compose,
  depois rode `uv run --env-file .env migrate` e, para ter dados fictícios,
  `uv run --env-file .env seed`.
- A documentação está em três línguas: inglês, português do Brasil (`.pt-BR.md`) e espanhol latino-americano (`.es-419.md`). Isso vale para todo documento da raiz e
  toda página de `docs/`, menos as poucas que só existem em inglês. Mude as três versões no mesmo pull request. Se você não fala uma delas, diga.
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

Use os templates de issue (Bug report ou Feature request) ao abrir uma issue. Uma falha de
segurança nunca vai numa issue, que todo mundo pode ler: o [SECURITY.pt-BR.md](SECURITY.pt-BR.md) mostra como enviá-la em particular.

## O que fica de fora

Antes de você gastar o seu tempo, estas são as ideias que a gente recusaria, por melhor que fosse o código:

- frontend, envio de e-mail e cadastro público: só um admin cria usuários
- microsserviços, ou mais tabelas do que usuários, tokens e convites pedem
- um ORM para as consultas
- MariaDB, ou qualquer outro banco
- réplicas, failover ou backup do banco no chart, ou o chart de banco de outra pessoa: para isso existe o modo externo
- uma lista de access tokens revogados: eles vivem 15 minutos
- uma rota para bloquear um usuário à mão: só senhas erradas bloqueiam, e inativar já corta o acesso

As [decisões](docs/adr/README.pt-BR.md) dizem por quê. Se você acha que uma delas está errada, abra uma issue antes do código.

## Achou que exageramos? Dá para piorar.

Este projeto já tem duas APIs, dois bancos e um pato de gravata. Se você sabe como deixá-lo ainda mais **OverKill**, abra uma [issue](../../issues) ou mande um PR: a próxima versão pode levar a sua assinatura.

E não precisa de nada grandioso. Corrigir uma vírgula, apontar uma frase confusa ou fazer uma pergunta também é contribuir. Para uma ideia grande, comece por uma issue, e a gente conversa antes de você
gastar o seu fim de semana.

*Só não vale deploy na sexta à noite.* 🦆
