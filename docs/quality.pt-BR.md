# Qualidade

[English](quality.md) · **Português (Brasil)** · [Español (Latinoamérica)](quality.es-419.md)

Como conferimos o projeto, e como rodar cada checagem na sua máquina. O CI roda tudo isto a cada mudança, menos a checagem das políticas de rede:
[CI/CD](xok.pt-BR.md#cicd) mostra o caminho, passo a passo. O Docker precisa estar rodando para os testes e para o QA.

## Os comandos

```bash
# Python
uv run pytest                 # os testes, no PostgreSQL e no MySQL
uv run pytest --cov           # com cobertura de branches por arquivo (falha abaixo de 97%)
uv run ruff check .           # erros comuns
uv run ruff format --check .  # formatação
uv run pyright                # tipos
uv run codespell              # ortografia em inglês

# Go (precisa do Go, e do uv para as tabelas)
scripts/go_test.sh            # os testes, nos dois bancos, com cobertura (falha abaixo de 95%)
(cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
```

O chart Helm também tem os seus testes, `uv run pytest tests/test_chart.py`, que precisam do Helm e de nenhum cluster. As políticas de rede são testadas num cluster de verdade:
veja [Checagem das regras de rede](infrastructure.pt-BR.md#checagem-das-regras-de-rede).

## Os testes

Eles usam um PostgreSQL e um MySQL de verdade, nunca um de mentira. O [testcontainers](https://testcontainers.com/) sobe os dois uma vez por execução, de imagens fixadas, e os apaga no
fim. `--engine postgresql` ou `--engine mysql` roda só um deles. O CI fornece os seus, em `TEST_DATABASE_URL` e `TEST_MYSQL_DATABASE_URL`.

O que eles olham:

- **O contrato.** Mais de 1.400 requisições com as respostas exatas. As duas APIs precisam dar as mesmas.
- **As regras:** senhas, bloqueio, papéis, tokens, convites e o último admin. E todas as rotas, para cada papel e cada tipo de token.
- **Duas requisições ao mesmo tempo:** o mesmo refresh token duas vezes, um login durante uma troca de senha, dois admins removidos no mesmo instante. Cada um desses testes falha se a sua trava for removida.
- **O banco:** cada migration de ida e de volta, a cópia de um banco para o outro, deadlocks, e um servidor que para de responder.
- **Valores aleatórios.** O [Hypothesis](https://hypothesis.readthedocs.io/) inventa nomes, e-mails e senhas, para achar os que ninguém imaginou.
- **O que fica em volta do código:** os comandos, o que o Compose e o chart fazem de cada escolha, e as versões escritas em mais de um lugar.

`uv run pytest tests/test_mcp_server.py tests/test_mcp_write_tools.py tests/test_mcp_http.py --api go` roda os testes do servidor MCP na API em Go.

## QA

Um robô, feito com o [Playwright](https://playwright.dev/python/), usa a API como uma pessoa usaria. Ele sobe um banco novo e a API, com chave e admin
aleatórios, passa por tudo e escreve um relatório. Fica em `qa/`, e o `uv run pytest` sozinho não o roda.

```bash
uv run playwright install chromium   # uma vez; sem ele, a suíte usa o Google Chrome instalado
uv run pytest qa                                     # Python no PostgreSQL, relatório em qa/output/
uv run pytest qa --engine mysql                      # o mesmo no MySQL
uv run pytest qa --api go                            # o mesmo na API em Go (precisa do Go)
uv run pytest qa --tls                               # com o banco por TLS, conferido
uv run pytest qa --api both                          # as duas APIs ao mesmo tempo, num banco só
uv run pytest qa --image dummy-user-manager:local    # nas imagens; a do Go e a do MCP têm a mesma tag
uv run pytest qa --qa-report docs/qa/qa-vX.Y.Z.png   # a imagem para uma release
```

O CI o roda para cada API em cada banco, com e sem TLS, e mais uma vez nas imagens. Para o `--image`, gere as três antes: os comandos estão no começo do `docker/Dockerfile` e do
`docker/go.Dockerfile`. A página `/docs` carrega os scripts da internet, então essa parte precisa dela.

Por onde ele passa:

- **Login:** uma senha errada e um e-mail desconhecido recebem a mesma resposta
- **Tokens:** a renovação, um refresh token já gasto que encerra todas as sessões, um encerrado por logout ou senha nova que não encerra nenhuma outra, e tokens ausentes, adulterados ou de outro tipo
- **Papéis:** um usuário recebe 403 em toda rota de admin
- **O próprio perfil:** um papel enviado ali é ignorado, e uma senha nova encerra as sessões antigas
- **Tokens pessoais e convites:** o que cada um pode, e o que não pode
- **Estado:** uma inativação corta o acesso na hora, mesmo de um token anterior; cinco senhas erradas bloqueiam; o último admin não pode ser removido nem bloqueado
- **A página `/docs`:** o botão **Authorize** faz login, num navegador de verdade

Este é o relatório da 4.0.1, com a API em Python no PostgreSQL. As outras combinações passam pelo mesmo. Os da [1.0.0](qa/qa-v1.0.0.png), da [2.0.0](qa/qa-v2.0.0.png), da [3.0.0](qa/qa-v3.0.0.png) e da [4.0.0](qa/qa-v4.0.0.png) também estão aqui.

![Relatório de QA da versão 4.0.1](qa/qa-v4.0.1.png)

## A documentação

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
uv run python scripts/project_tree.py --check
```

- O [LanguageTool](https://languagetool.org/) lê a gramática e a ortografia nas três línguas. Precisa do Java 17 ou mais novo, e o script o baixa uma vez em `.cache/`.
- O `check_docs.py` procura links quebrados, e traduções cujos títulos, tabelas ou blocos de código não são os da página em inglês.
- O `project_tree.py` falha quando um arquivo falta no [mapa do projeto](tree.pt-BR.md).

### O site

O site mostra estes mesmos textos. Para montá-lo, você precisa do Node do `site/package.json`:

```bash
npm ci --prefix site
npm run build --prefix site
uv run python scripts/check_site.py   # cada link, e cada diagrama num navegador de verdade
npm run dev --prefix site             # ou veja enquanto escreve (rode de novo para ver uma mudança)
```

## Antes de cada commit

```bash
uv run pre-commit install           # uma vez: daí em diante ele roda sozinho
uv run pre-commit run --all-files   # ou quando você quiser
```

Ele roda codespell, ruff, pyright e algumas checagens dos arquivos, nas mesmas versões do CI.
