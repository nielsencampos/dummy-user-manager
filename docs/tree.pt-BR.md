<!-- Written by scripts/project_tree.py from scripts/tree.toml. Do not edit it. -->

# O mapa do projeto

[English](tree.md) · **Português (Brasil)** · [Español (Latinoamérica)](tree.es-419.md)

Para que serve cada pasta e cada arquivo. Primeiro um caminho curto, para ver as camadas trabalhando. Depois o mapa inteiro, com pastas que se abrem com um clique.

Para entender como as partes se encaixam, leia a [arquitetura](architecture.pt-BR.md).

## Siga um login

O melhor jeito de entrar no código é seguir uma requisição da porta até o banco. Esta é a `POST /auth/token`, com um e-mail e uma senha. Escolha
uma coluna, Python ou Go, e leia as funções em ordem. Depois olhe a outra coluna: os passos são os mesmos.

| | O que acontece | Python | Go |
|---|---|---|---|
| 1 | A rota recebe o formulário. Conhece HTTP, e nenhuma regra | [`auth.py`](../src/dummy_user_manager/api/routes/auth.py)<br>`login` | [`auth.go`](../go/internal/api/auth.go)<br>`login` |
| 2 | O service de autenticação junta outros dois: usuários e tokens | [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py)<br>`login` | [`auth.go`](../go/internal/service/auth.go)<br>`Login` |
| 3 | As regras: comparar a senha, contar uma falha, recusar um usuário bloqueado | [`user_service.py`](../src/dummy_user_manager/services/user_service.py)<br>`login` | [`users.go`](../go/internal/service/users.go)<br>`Login` |
| 4 | O usuário é lido pelo e-mail. Aqui está o SQL | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`get_by_email` | [`users.go`](../go/internal/repository/users.go)<br>`GetByEmail` |
| 5 | Com a senha certa, começa uma transação. Ela pode rodar de novo depois de um deadlock | [`database.py`](../src/dummy_user_manager/db/database.py)<br>`run` | [`database.go`](../go/internal/repository/database.go)<br>`Run` |
| 6 | A linha do usuário é travada, e lida de novo | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`lock` | [`users.go`](../go/internal/repository/users.go)<br>`Lock` |
| 7 | Os tokens são criados | [`token_service.py`](../src/dummy_user_manager/services/token_service.py)<br>`start_session` | [`tokens.go`](../go/internal/service/tokens.go)<br>`StartSession` |
| 8 | O hash do refresh token é guardado, e a transação termina | [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py)<br>`create` | [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go)<br>`Create` |
| 9 | Por baixo de tudo, o que muda entre PostgreSQL e MySQL | [`base.py`](../src/dummy_user_manager/db/engines/base.py)<br>`Engine` | [`engine.go`](../go/internal/repository/engine.go)<br>`engine` |

Olhe de novo o passo 6: o usuário foi lido no passo 4, então por que ler outra vez? Porque, entre os dois, alguém pode ter trocado a senha. A
[arquitetura](architecture.pt-BR.md#um-login) conta o resto, com um desenho, e há um teste que falha sem essa trava, em
[Python](../tests/test_concurrency.py) e em [Go](../go/internal/service/races_test.go).

## O mapa inteiro

Clique numa pasta para abri-la. Um documento em três línguas aparece uma vez, e o link leva ao da sua.

- [`.dockerignore`](../.dockerignore): O que fica fora das imagens Docker.
- [`.env.example`](../.env.example): Todas as configurações, com um comentário. Copie para `.env` e preencha.
- [`.gitattributes`](../.gitattributes): Diz ao git e ao GitHub como tratar alguns arquivos.
- [`.gitignore`](../.gitignore): O que nunca entra no repositório, como o `.env`.
- [`.pre-commit-config.yaml`](../.pre-commit-config.yaml): As checagens que rodam na sua máquina antes de cada commit.
- [`.python-version`](../.python-version): A versão do Python para desenvolver.
- [`CLAUDE.md`](../CLAUDE.md): As regras do projeto, para assistentes e para pessoas. Só em inglês.
- [`CODE_OF_CONDUCT.pt-BR.md`](../CODE_OF_CONDUCT.pt-BR.md): Como a gente se trata aqui.
- [`CONTRIBUTING.pt-BR.md`](../CONTRIBUTING.pt-BR.md): Como mudar alguma coisa e enviar.
- [`LICENSE`](../LICENSE): MIT: use, mude, compartilhe.
- [`README.pt-BR.md`](../README.pt-BR.md): A porta de entrada: o que é, como instalar e configurar, e onde ler o resto.
- [`SECURITY.pt-BR.md`](../SECURITY.pt-BR.md): Como relatar uma vulnerabilidade em particular.
- [`alembic.ini`](../alembic.ini): Só para criar uma migration nova pela linha de comando.
- [`pyproject.toml`](../pyproject.toml): O pacote Python: versão, dependências, comandos, e as configurações das ferramentas.
- [`uv.lock`](../uv.lock): A versão exata de cada dependência do Python. Quem escreve é o uv, nunca à mão.

<details>
<summary><b>.claude/</b>: Instruções para o assistente de IA que trabalha no código.</summary>
<blockquote>


<details>
<summary><b>skills/</b>: Receitas que o assistente segue quando alguém pede pelo nome.</summary>
<blockquote>


<details>
<summary><b>ponytail-audit/</b>: Uma revisão do repositório inteiro.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-audit/SKILL.md): O que procurar no repositório inteiro. Só relata, não muda nada.

</blockquote>
</details>

<details>
<summary><b>ponytail-review/</b>: Uma revisão de uma mudança.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-review/SKILL.md): O que procurar numa mudança. Só relata, não muda nada.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>.github/</b>: O que o GitHub lê: a automação e os formulários.</summary>
<blockquote>

- [`FUNDING.yml`](../.github/FUNDING.yml): O botão para apoiar o projeto.
- [`dependabot.yml`](../.github/dependabot.yml): No que o robô que propõe atualizações pode mexer, e quando.
- [`pull_request_template.md`](../.github/pull_request_template.md): O texto com que um pull request novo começa.

<details>
<summary><b>ISSUE_TEMPLATE/</b>: Os formulários de uma issue nova.</summary>
<blockquote>

- [`bug_report.md`](../.github/ISSUE_TEMPLATE/bug_report.md): O formulário para relatar um bug.
- [`feature_request.md`](../.github/ISSUE_TEMPLATE/feature_request.md): O formulário para sugerir uma ideia.

</blockquote>
</details>

<details>
<summary><b>workflows/</b>: O que roda sozinho no GitHub.</summary>
<blockquote>

- [`ci.yml`](../.github/workflows/ci.yml): As checagens de cada mudança, e a publicação das imagens, do chart e do site.
- [`netpol.yml`](../.github/workflows/netpol.yml): A checagem das políticas de rede num cluster de verdade. Começa à mão.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>api/</b>: Não é uma API: é o contrato que as duas seguem. As rotas estão em <code>src/dummy_user_manager/api/</code> e em <code>go/internal/api/</code>.</summary>
<blockquote>

- [`README.md`](../api/README.md): O que há nesta pasta. Só em inglês.
- [`openapi.yaml`](../api/openapi.yaml): As rotas, o que cada uma recebe e o que pode responder. Exportado do código Python.

<details>
<summary><b>cases/</b>: Mais de 1.400 requisições e as respostas exatas. As respostas são gravadas, nunca escritas à mão.</summary>
<blockquote>

- [`access.json`](../api/cases/access.json), [`bodies.json`](../api/cases/bodies.json), [`emails.json`](../api/cases/emails.json), [`http.json`](../api/cases/http.json), [`ids.json`](../api/cases/ids.json), [`json.json`](../api/cases/json.json), [`login.json`](../api/cases/login.json), [`names.json`](../api/cases/names.json), [`passwords.json`](../api/cases/passwords.json), [`query.json`](../api/cases/query.json), [`routes.json`](../api/cases/routes.json), [`values.json`](../api/cases/values.json): As requisições de um assunto, como diz o nome, com as respostas.
- [`setup.json`](../api/cases/setup.json): O ponto de partida de toda requisição: usuários, tokens e configurações, tudo inventado.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>assets/</b>: Imagens que a documentação mostra.</summary>
<blockquote>

- [`duck.svg`](../assets/duck.svg): Só o pato, para o site.
- [`logo.png`](../assets/logo.png), [`logo.svg`](../assets/logo.svg): O pato de gravata.
- [`xok.png`](../assets/xok.png), [`xok.svg`](../assets/xok.svg): O mesmo pato, atingido por um raio: o selo [XOK](xok.pt-BR.md).

</blockquote>
</details>

<details>
<summary><b>charts/</b>: A instalação no Kubernetes, com o Helm. Não há outros manifests.</summary>
<blockquote>


<details>
<summary><b>dummy-user-manager/</b>: O chart Helm: o que ele pergunta (<code>values.yaml</code>) e o que ele cria (<code>templates/</code>).</summary>
<blockquote>

- [`.helmignore`](../charts/dummy-user-manager/.helmignore): O que fica fora do chart empacotado.
- [`Chart.yaml`](../charts/dummy-user-manager/Chart.yaml): O nome e a versão do chart.
- [`values.schema.json`](../charts/dummy-user-manager/values.schema.json): Recusa um valor que não existe ou é do tipo errado.
- [`values.yaml`](../charts/dummy-user-manager/values.yaml): Toda escolha de uma instalação, com o padrão e um comentário. Nunca um segredo.

<details>
<summary><b>templates/</b>: Os objetos do Kubernetes. Cada um lê os values, e nenhum tem um segredo fixo.</summary>
<blockquote>

- [`NOTES.txt`](../charts/dummy-user-manager/templates/NOTES.txt): O que o Helm mostra depois de instalar: os próximos passos.
- [`_helpers.tpl`](../charts/dummy-user-manager/templates/_helpers.tpl): Os pedaços que os outros templates compartilham, como nomes, labels e como descrever um banco.
- [`checks.yaml`](../charts/dummy-user-manager/templates/checks.yaml): Não cria nada: interrompe uma instalação cujos values se contradizem.
- [`configmap.yaml`](../charts/dummy-user-manager/templates/configmap.yaml): As configurações da API que não são segredo.
- [`copy.yaml`](../charts/dummy-user-manager/templates/copy.yaml): O Job que leva os dados para o outro banco, só enquanto você pedir.
- [`deployment.yaml`](../charts/dummy-user-manager/templates/deployment.yaml): Os pods da API, com as migrations antes deles.
- [`mcp.yaml`](../charts/dummy-user-manager/templates/mcp.yaml): O servidor MCP como serviço, quando está ligado.
- [`mysql-secret.yaml`](../charts/dummy-user-manager/templates/mysql-secret.yaml): A senha do MySQL, gerada uma vez.
- [`mysql.yaml`](../charts/dummy-user-manager/templates/mysql.yaml): O MySQL no cluster: um pod e o volume dele.
- [`networkpolicy.yaml`](../charts/dummy-user-manager/templates/networkpolicy.yaml): O que a API pode alcançar, e quem pode alcançá-la.
- [`pdb.yaml`](../charts/dummy-user-manager/templates/pdb.yaml): Mantém um pod da API de pé enquanto uma máquina é esvaziada.
- [`postgresql-secret.yaml`](../charts/dummy-user-manager/templates/postgresql-secret.yaml): A senha do PostgreSQL, gerada uma vez.
- [`postgresql.yaml`](../charts/dummy-user-manager/templates/postgresql.yaml): O PostgreSQL no cluster: um pod e o volume dele.
- [`secret.yaml`](../charts/dummy-user-manager/templates/secret.yaml): A chave que assina os tokens, gerada uma vez se você não trouxer a sua.
- [`service.yaml`](../charts/dummy-user-manager/templates/service.yaml): O endereço da API dentro do cluster.
- [`serviceaccount.yaml`](../charts/dummy-user-manager/templates/serviceaccount.yaml): Uma conta para os pods, para clusters que exigem uma.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docker/</b>: As imagens, e como rodar tudo numa máquina com o Compose.</summary>
<blockquote>

- [`Dockerfile`](../docker/Dockerfile): As duas imagens em Python: a API com as migrations, e o servidor MCP.
- [`docker-compose.api-go.yml`](../docker/docker-compose.api-go.yml), [`docker-compose.api-python.yml`](../docker/docker-compose.api-python.yml): O que muda com a API escolhida.
- [`docker-compose.base.yml`](../docker/docker-compose.base.yml): O que toda combinação tem.
- [`docker-compose.db-external.yml`](../docker/docker-compose.db-external.yml), [`docker-compose.db-mysql.yml`](../docker/docker-compose.db-mysql.yml), [`docker-compose.db-postgresql.yml`](../docker/docker-compose.db-postgresql.yml): O que muda com o banco escolhido.
- [`docker-compose.yml`](../docker/docker-compose.yml): O que você inicia. Junta os outros, conforme o que o `.env` escolhe.
- [`go.Dockerfile`](../docker/go.Dockerfile): A imagem da API em Go: o programa e mais nada.

<details>
<summary><b>examples/</b>: Um <code>.env</code> pronto para cada combinação, sem nenhum segredo.</summary>
<blockquote>

- [`go-mysql.env`](../docker/examples/go-mysql.env), [`go-postgresql.env`](../docker/examples/go-postgresql.env), [`python-mysql.env`](../docker/examples/python-mysql.env), [`python-postgresql.env`](../docker/examples/python-postgresql.env): A combinação do nome. Copie para `.env` e preencha as senhas.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docs/</b>: O que explica o projeto. Cada texto em três línguas, com poucas exceções.</summary>
<blockquote>

- [`SESSION_PROMPT.pt-BR.md`](../docs/SESSION_PROMPT.pt-BR.md): O que colar no início de uma sessão com um assistente de IA.
- [`api-reference.pt-BR.md`](../docs/api-reference.pt-BR.md): Todas as rotas da API, com exemplos, as regras de validação e os erros.
- [`architecture.pt-BR.md`](../docs/architecture.pt-BR.md): Como tudo se encaixa, por quê, e quais são os limites.
- [`contract.md`](../docs/contract.md): O que as duas APIs devem fazer e uma resposta não mostra. Só em inglês.
- [`data-model.pt-BR.md`](../docs/data-model.pt-BR.md): Todas as tabelas e colunas do banco, com o tipo, as regras e o motivo.
- [`eks-rds.pt-BR.md`](../docs/eks-rds.pt-BR.md): Como instalar no Amazon EKS com o banco no RDS.
- [`infrastructure.pt-BR.md`](../docs/infrastructure.pt-BR.md): O cluster de teste, a checagem das regras de rede, como apertá-las, e as configurações do GitHub em Terraform.
- [`mcp-server.pt-BR.md`](../docs/mcp-server.pt-BR.md): O servidor MCP: as ferramentas, as configurações, como rodar, e as notas de segurança.
- [`quality.pt-BR.md`](../docs/quality.pt-BR.md): Os testes, o QA e as outras checagens, e como rodar cada uma.
- [`switch-database-kubernetes.pt-BR.md`](../docs/switch-database-kubernetes.pt-BR.md): Como mudar para o outro banco num cluster.
- [`switch-database.pt-BR.md`](../docs/switch-database.pt-BR.md): Como mudar para o outro banco com o Docker Compose, ou à mão.
- [`template.pt-BR.md`](../docs/template.pt-BR.md): O que mudar num repositório criado a partir deste template.
- [`tree.pt-BR.md`](../docs/tree.pt-BR.md): Este mapa. Quem escreve é o `scripts/project_tree.py`.
- [`upgrading.pt-BR.md`](../docs/upgrading.pt-BR.md): Como atualizar a partir da 3.x e da 2.x, com os dados, e como voltar.
- [`xok.pt-BR.md`](../docs/xok.pt-BR.md): XGH, CI/CD e XOK, o que basta para a maioria dos projetos, as histórias e o manifesto.

<details>
<summary><b>adr/</b>: As decisões que poderiam ter sido outras, uma por página: as opções, a escolha e o preço.</summary>
<blockquote>

- [`0001-two-apis-one-recorded-contract.pt-BR.md`](../docs/adr/0001-two-apis-one-recorded-contract.pt-BR.md), [`0002-one-sql-for-two-databases.pt-BR.md`](../docs/adr/0002-one-sql-for-two-databases.pt-BR.md), [`0003-one-owner-for-the-schema.pt-BR.md`](../docs/adr/0003-one-owner-for-the-schema.pt-BR.md), [`0004-races-are-settled-in-the-database.pt-BR.md`](../docs/adr/0004-races-are-settled-in-the-database.pt-BR.md), [`0005-the-last-admin-is-never-blocked.pt-BR.md`](../docs/adr/0005-the-last-admin-is-never-blocked.pt-BR.md), [`0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md`](../docs/adr/0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md), [`0007-a-program-never-holds-a-login.pt-BR.md`](../docs/adr/0007-a-program-never-holds-a-login.pt-BR.md), [`0008-mcp-server-is-a-client.pt-BR.md`](../docs/adr/0008-mcp-server-is-a-client.pt-BR.md), [`0009-go-with-the-standard-library.pt-BR.md`](../docs/adr/0009-go-with-the-standard-library.pt-BR.md), [`0010-the-breach-check-fails-open.pt-BR.md`](../docs/adr/0010-the-breach-check-fails-open.pt-BR.md), [`0011-changing-databases-stops-the-api.pt-BR.md`](../docs/adr/0011-changing-databases-stops-the-api.pt-BR.md), [`0012-one-database-pod-and-tested-policies.pt-BR.md`](../docs/adr/0012-one-database-pod-and-tested-policies.pt-BR.md), [`0013-nobody-bypasses-the-main-branch.pt-BR.md`](../docs/adr/0013-nobody-bypasses-the-main-branch.pt-BR.md), [`0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md`](../docs/adr/0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md): Uma decisão cada, como diz o nome.
- [`README.pt-BR.md`](../docs/adr/README.pt-BR.md): A lista das decisões.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: O que o QA encontrou em cada versão, numa imagem.</summary>
<blockquote>

- [`qa-v1.0.0.png`](../docs/qa/qa-v1.0.0.png), [`qa-v2.0.0.png`](../docs/qa/qa-v2.0.0.png), [`qa-v3.0.0.png`](../docs/qa/qa-v3.0.0.png), [`qa-v4.0.0.png`](../docs/qa/qa-v4.0.0.png), [`qa-v4.0.1.png`](../docs/qa/qa-v4.0.1.png): O relatório de QA de uma versão passada.

</blockquote>
</details>

<details>
<summary><b>releases/</b>: O que mudou em cada versão.</summary>
<blockquote>

- [`v2.0.0.pt-BR.md`](../docs/releases/v2.0.0.pt-BR.md), [`v3.0.0.pt-BR.md`](../docs/releases/v3.0.0.pt-BR.md), [`v4.0.0.pt-BR.md`](../docs/releases/v4.0.0.pt-BR.md), [`v4.0.1.pt-BR.md`](../docs/releases/v4.0.1.pt-BR.md): As notas daquela versão.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>go/</b>: A API em Go: as mesmas respostas, de outra cozinha.</summary>
<blockquote>

- [`.golangci.yml`](../go/.golangci.yml): As regras do linter de Go.
- [`go.mod`](../go/go.mod): A versão do Go, e as dependências.
- [`go.sum`](../go/go.sum): A impressão digital de cada dependência. Quem escreve é o Go, nunca à mão.

<details>
<summary><b>cmd/</b>: Os programas. Há um.</summary>
<blockquote>


<details>
<summary><b>api/</b>: O programa da API. Só o que junta as partes.</summary>
<blockquote>

- [`main.go`](../go/cmd/api/main.go): Comece a ler por aqui: configurações, banco, services, servidor, e uma parada limpa.
- [`main_test.go`](../go/cmd/api/main_test.go): Sobe e para o programa inteiro.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>internal/</b>: As camadas, cada uma na sua pasta. O nome <code>internal</code> quer dizer que nenhum outro projeto pode importá-las.</summary>
<blockquote>


<details>
<summary><b>api/</b>: A camada HTTP. Aqui não entra regra de negócio nem SQL.</summary>
<blockquote>

- [`api.go`](../go/internal/api/api.go): As checagens por que toda requisição passa, em ordem, antes do handler.
- [`api_test.go`](../go/internal/api/api_test.go), [`json_test.go`](../go/internal/api/json_test.go), [`multipart_test.go`](../go/internal/api/multipart_test.go), [`users_test.go`](../go/internal/api/users_test.go): Testes do arquivo de mesmo nome.
- [`auth.go`](../go/internal/api/auth.go): Login, refresh e logout.
- [`body.go`](../go/internal/api/body.go): Lê o corpo, com o limite de tamanho, e o formulário do login.
- [`contract_test.go`](../go/internal/api/contract_test.go): Envia toda requisição gravada e compara a resposta inteira.
- [`docs.go`](../go/internal/api/docs.go): Serve o contrato e as páginas que o mostram.
- [`first_admin.go`](../go/internal/api/first_admin.go): Cria o primeiro admin quando a API sobe.
- [`health.go`](../go/internal/api/health.go): As duas checagens de saúde.
- [`invites.go`](../go/internal/api/invites.go): As rotas dos convites.
- [`json.go`](../go/internal/api/json.go): Um leitor de JSON que dá os mesmos erros que o do Python. [O motivo](adr/0009-go-with-the-standard-library.pt-BR.md).
- [`middleware.go`](../go/internal/api/middleware.go): O que envolve toda requisição: cabeçalhos, erros, e terminar o que começou.
- [`multipart.go`](../go/internal/api/multipart.go): O login em `multipart`, lido como o `python-multipart` lê na API em Python, corpos quebrados inclusive.
- [`openapi.json`](../go/internal/api/openapi.json): Uma cópia do contrato, dentro do programa. Quem escreve é um script.
- [`personal_tokens.go`](../go/internal/api/personal_tokens.go): As rotas dos tokens pessoais.
- [`responses.go`](../go/internal/api/responses.go): Escreve as respostas, e transforma erros nelas.
- [`router.go`](../go/internal/api/router.go): Acha a rota de uma requisição, com o 404 e o 405 do contrato.
- [`routes.go`](../go/internal/api/routes.go): A tabela de rotas, e quem pode chamar cada uma.
- [`schemas.go`](../go/internal/api/schemas.go): Os campos que cada rota recebe.
- [`users.go`](../go/internal/api/users.go): As rotas dos usuários.
- [`validation.go`](../go/internal/api/validation.go): Confere cada campo, com as mensagens do contrato.

<details>
<summary><b>pages/</b>: As páginas de <code>/docs</code> e <code>/redoc</code>. Cópias, escritas por um script.</summary>
<blockquote>

- [`docs.html`](../go/internal/api/pages/docs.html), [`oauth2-redirect.html`](../go/internal/api/pages/oauth2-redirect.html), [`redoc.html`](../go/internal/api/pages/redoc.html): As mesmas páginas que a API em Python serve.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>client/</b>: Chamadas a outros serviços.</summary>
<blockquote>

- [`pwned_passwords.go`](../go/internal/client/pwned_passwords.go): Pergunta ao Pwned Passwords se uma senha vazou, sem contar qual.
- [`pwned_passwords_test.go`](../go/internal/client/pwned_passwords_test.go): Testes dessa chamada, sem rede.

</blockquote>
</details>

<details>
<summary><b>config/</b>: As configurações, lidas uma vez ao subir. Ninguém mais lê o ambiente.</summary>
<blockquote>

- [`config.go`](../go/internal/config/config.go): Cada configuração, o padrão e o erro dela.
- [`config_test.go`](../go/internal/config/config_test.go): Testes das configurações.
- [`database.go`](../go/internal/config/database.go): Lê a `DATABASE_URL`, que escolhe o banco.
- [`secret.go`](../go/internal/config/secret.go): Um texto que nunca se mostra num log.

</blockquote>
</details>

<details>
<summary><b>dbtest/</b>: Só para os testes.</summary>
<blockquote>

- [`dbtest.go`](../go/internal/dbtest/dbtest.go): Dá a cada teste um PostgreSQL e um MySQL de verdade.

</blockquote>
</details>

<details>
<summary><b>repository/</b>: O único lugar com SQL. Nenhuma regra sobre quem pode o quê.</summary>
<blockquote>

- [`database.go`](../go/internal/repository/database.go): Empresta conexões, e roda uma transação de novo depois de um deadlock.
- [`database_test.go`](../go/internal/repository/database_test.go): Testes das transações e do que cada escrita muda.
- [`dial.go`](../go/internal/repository/dial.go), [`dial_linux.go`](../go/internal/repository/dial_linux.go), [`dial_other.go`](../go/internal/repository/dial_other.go): Abre a conexão de modo que um servidor que sumiu seja notado em segundos; uma parte é só para Linux.
- [`dial_linux_test.go`](../go/internal/repository/dial_linux_test.go), [`dial_test.go`](../go/internal/repository/dial_test.go): Testes disso.
- [`engine.go`](../go/internal/repository/engine.go): A lista do que muda entre os dois bancos.
- [`errors.go`](../go/internal/repository/errors.go): Erros do banco, sem nada secreto no texto.
- [`invites.go`](../go/internal/repository/invites.go): O SQL dos convites.
- [`mysql.go`](../go/internal/repository/mysql.go): O que é só do MySQL.
- [`personal_tokens.go`](../go/internal/repository/personal_tokens.go): O SQL dos tokens pessoais.
- [`postgresql.go`](../go/internal/repository/postgresql.go): O que é só do PostgreSQL.
- [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go): O SQL dos refresh tokens.
- [`schema.go`](../go/internal/repository/schema.go): Recusa um banco cujas tabelas não existem ou estão velhas.
- [`tls_test.go`](../go/internal/repository/tls_test.go): Testes do certificado do banco: certo, de outra CA, para outro nome.
- [`users.go`](../go/internal/repository/users.go): O SQL dos usuários, com as travas.

</blockquote>
</details>

<details>
<summary><b>service/</b>: As regras de negócio. Aqui não entra HTTP nem SQL.</summary>
<blockquote>

- [`auth.go`](../go/internal/service/auth.go): Login, refresh, logout, e quem está por trás de um token.
- [`changes_races_test.go`](../go/internal/service/changes_races_test.go): O mesmo para o último admin, as senhas, os convites e os tokens pessoais.
- [`crossover_test.go`](../go/internal/service/crossover_test.go): O que uma API faz é usado na outra: senhas, tokens e convites.
- [`email.go`](../go/internal/service/email.go): Quais e-mails são válidos, e em que forma são guardados.
- [`email_test.go`](../go/internal/service/email_test.go), [`invites_test.go`](../go/internal/service/invites_test.go), [`personal_tokens_test.go`](../go/internal/service/personal_tokens_test.go), [`tokens_test.go`](../go/internal/service/tokens_test.go), [`user_changes_test.go`](../go/internal/service/user_changes_test.go), [`users_test.go`](../go/internal/service/users_test.go): Testes do arquivo de mesmo nome.
- [`errors.go`](../go/internal/service/errors.go): O que um service pode recusar, e com que palavras.
- [`ids.go`](../go/internal/service/ids.go): Lê um ID como o Python lê.
- [`invites.go`](../go/internal/service/invites.go): As regras dos convites.
- [`names.go`](../go/internal/service/names.go): Quais nomes são válidos.
- [`passwords.go`](../go/internal/service/passwords.go): Faz o hash das senhas e as compara.
- [`personal_tokens.go`](../go/internal/service/personal_tokens.go): As regras dos tokens pessoais.
- [`races_test.go`](../go/internal/service/races_test.go): Duas requisições ao mesmo tempo num usuário: login e refresh. Cada teste falha sem a sua trava.
- [`service_test.go`](../go/internal/service/service_test.go): O que os outros testes desta pasta compartilham, como um relógio que anda.
- [`tokens.go`](../go/internal/service/tokens.go): Assina access tokens, e troca refresh tokens.
- [`user_changes.go`](../go/internal/service/user_changes.go): O que se faz com um usuário que já existe.
- [`users.go`](../go/internal/service/users.go): A criação de um usuário, o login, o bloqueio e o último admin.

<details>
<summary><b>testdata/</b>: O que os testes desta pasta usam.</summary>
<blockquote>

- [`python_api.py`](../go/internal/service/testdata/python_api.py): O lado Python da troca entre as duas APIs.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>infra/</b>: A infraestrutura como código, com o Terraform.</summary>
<blockquote>


<details>
<summary><b>github/</b>: As configurações deste repositório no GitHub. Só quem mantém o projeto aplica.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/github/.terraform.lock.hcl): A versão exata dos providers.
- [`imports.tf`](../infra/github/imports.tf): Traz o que já existia, em vez de criar de novo.
- [`main.tf`](../infra/github/main.tf): As configurações, as opções de segurança, onde o site é publicado e a proteção da branch principal.
- [`outputs.tf`](../infra/github/outputs.tf): O que ele conta no final.
- [`terraform.tfvars`](../infra/github/terraform.tfvars): Os valores: o nome, a descrição e os topics.
- [`variables.tf`](../infra/github/variables.tf): O que você pode escolher.
- [`versions.tf`](../infra/github/versions.tf): As versões do Terraform e dos providers.

</blockquote>
</details>

<details>
<summary><b>local/</b>: Um cluster descartável na sua máquina, para experimentar o chart.</summary>
<blockquote>


<details>
<summary><b>app/</b>: Depois o chart, instalado nele.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/app/.terraform.lock.hcl): A versão exata dos providers.
- [`main.tf`](../infra/local/app/main.tf): O namespace, os segredos de teste e a instalação.
- [`outputs.tf`](../infra/local/app/outputs.tf): O que ele conta no final.
- [`variables.tf`](../infra/local/app/variables.tf): O que você pode escolher.
- [`versions.tf`](../infra/local/app/versions.tf): As versões do Terraform e dos providers.

</blockquote>
</details>

<details>
<summary><b>cluster/</b>: Primeiro o cluster, com o kind.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/cluster/.terraform.lock.hcl): A versão exata dos providers.
- [`main.tf`](../infra/local/cluster/main.tf): Cria o cluster e carrega as imagens.
- [`outputs.tf`](../infra/local/cluster/outputs.tf): O que ele conta no final.
- [`variables.tf`](../infra/local/cluster/variables.tf): O que você pode escolher.
- [`versions.tf`](../infra/local/cluster/versions.tf): As versões do Terraform e dos providers.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>logs/</b>: Onde a API em Python escreve os logs. Eles nunca entram no repositório.</summary>
<blockquote>

- [`.gitkeep`](../logs/.gitkeep): Vazio: só faz a pasta existir.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: Um robô que usa a API como uma pessoa usaria, e escreve um relatório.</summary>
<blockquote>

- [`__init__.py`](../qa/__init__.py): Faz da pasta um pacote Python.
- [`conftest.py`](../qa/conftest.py): Sobe um banco e a API que você pedir, e escreve o relatório no final.
- [`report.py`](../qa/report.py): Junta cada checagem e desenha o relatório.
- [`test_api_qa.py`](../qa/test_api_qa.py): O passeio inteiro pela API, cada passo em cima do anterior.
- [`test_both_qa.py`](../qa/test_both_qa.py): As duas APIs ao mesmo tempo, num banco só.
- [`test_image_qa.py`](../qa/test_image_qa.py): As imagens finais: sem root, e o servidor MCP responde.
- [`test_swagger_qa.py`](../qa/test_swagger_qa.py): Faz login na página `/docs`, num navegador de verdade.
- [`test_tls_qa.py`](../qa/test_tls_qa.py): A API se recusa a subir com o certificado errado.

</blockquote>
</details>

<details>
<summary><b>scripts/</b>: Ferramentas para quem trabalha no projeto. Nada daqui roda em produção.</summary>
<blockquote>

- [`check_docs.py`](../scripts/check_docs.py): Confere os links da documentação, e se as três línguas têm a mesma estrutura.
- [`check_site.py`](../scripts/check_site.py): Segue cada link do site, e desenha cada diagrama num navegador.
- [`check_text.py`](../scripts/check_text.py): Confere gramática e ortografia, com o LanguageTool.
- [`export_openapi.py`](../scripts/export_openapi.py): Escreve o contrato a partir do código Python, e as cópias do Go.
- [`go_test.sh`](../scripts/go_test.sh): Roda os testes de Go nos dois bancos, com o mínimo de cobertura.
- [`k8s_netpol_check.sh`](../scripts/k8s_netpol_check.sh): Prova as políticas de rede num cluster descartável.
- [`k8s_probe.py`](../scripts/k8s_probe.py): O que essa checagem roda dentro do cluster.
- [`languagetool.sh`](../scripts/languagetool.sh): Baixa e sobe o LanguageTool.
- [`project_tree.py`](../scripts/project_tree.py): Escreve este mapa, e falha quando um arquivo não tem frase.
- [`switch_database.sh`](../scripts/switch_database.sh): Muda uma instalação do Compose para o outro banco, com caminho de volta.
- [`text_check.toml`](../scripts/text_check.toml): As palavras que o LanguageTool erra, cada uma com o motivo.
- [`tree.toml`](../scripts/tree.toml): As frases deste mapa, nas três línguas.

</blockquote>
</details>

<details>
<summary><b>site/</b>: O site, feito dos textos de <code>docs/</code>. Nenhum texto da documentação é copiado para cá.</summary>
<blockquote>

- [`.gitignore`](../site/.gitignore): O que o build cria, páginas inclusive.
- [`astro.config.mjs`](../site/astro.config.mjs): O menu e o visual.
- [`home.pt-BR.md`](../site/home.pt-BR.md): A página inicial: o único texto que só existe no site.
- [`package-lock.json`](../site/package-lock.json), [`package.json`](../site/package.json): Os pacotes, em versões exatas, e o Node que o monta.
- [`prepare.mjs`](../site/prepare.mjs): Monta as páginas a partir dos textos: o título, a pasta de cada língua e os links.
- [`settings.mjs`](../site/settings.mjs): O endereço, as línguas, e a que versão levam os links para o código.

<details>
<summary><b>src/</b>: O que o Starlight, o gerador do site, lê.</summary>
<blockquote>

- [`content.config.ts`](../site/src/content.config.ts): Diz ao Starlight onde estão as páginas.
- [`site.css`](../site/src/site.css): As nossas cores, e como cabem os badges e os diagramas.

<details>
<summary><b>components/</b>: As partes do Starlight que mudamos: uma.</summary>
<blockquote>

- [`MarkdownContent.astro`](../site/src/components/MarkdownContent.astro): Desenha os diagramas do Mermaid.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>src/</b>: O código em Python.</summary>
<blockquote>


<details>
<summary><b>dummy_user_manager/</b>: O pacote: a API, as migrations, o servidor MCP e os comandos.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/__init__.py): O que o pacote mostra aos outros.
- [`main.py`](../src/dummy_user_manager/main.py): Comece a ler por aqui: a aplicação, o que acontece quando ela sobe e para, e as checagens de saúde.

<details>
<summary><b>_scripts/</b>: Os comandos, como <code>uv run serve</code>. Cada um tem o nome do seu arquivo, com hifens.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/_scripts/__init__.py): O que o pacote mostra aos outros.
- [`clean.py`](../src/dummy_user_manager/_scripts/clean.py): Apaga os caches e os logs do próprio projeto.
- [`create_admin.py`](../src/dummy_user_manager/_scripts/create_admin.py): Cria um admin.
- [`mcp_server.py`](../src/dummy_user_manager/_scripts/mcp_server.py): Sobe o servidor MCP para uma pessoa, por stdio.
- [`mcp_server_http.py`](../src/dummy_user_manager/_scripts/mcp_server_http.py): Sobe o servidor MCP como serviço.
- [`migrate.py`](../src/dummy_user_manager/_scripts/migrate.py): Espera o banco e deixa as tabelas em dia.
- [`migrate_db.py`](../src/dummy_user_manager/_scripts/migrate_db.py): Copia tudo para o outro banco.
- [`migrate_from_duckdb.py`](../src/dummy_user_manager/_scripts/migrate_from_duckdb.py): Traz os dados de uma instalação 2.x, uma vez.
- [`seed.py`](../src/dummy_user_manager/_scripts/seed.py): Cria os 26 usuários inventados.
- [`serve.py`](../src/dummy_user_manager/_scripts/serve.py): Sobe a API.

</blockquote>
</details>

<details>
<summary><b>api/</b>: A camada HTTP. Aqui não entra regra de negócio nem SQL.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/__init__.py): O que o pacote mostra aos outros.
- [`dependencies.py`](../src/dummy_user_manager/api/dependencies.py): Junta as partes, e decide quem está por trás de um token e o que pode chamar.
- [`docs.py`](../src/dummy_user_manager/api/docs.py): Serve `/docs` e `/redoc`.
- [`middleware.py`](../src/dummy_user_manager/api/middleware.py): O que envolve toda requisição: cabeçalhos, o limite de tamanho, erros inesperados.
- [`responses.py`](../src/dummy_user_manager/api/responses.py): Os erros que cada rota diz que pode dar.

<details>
<summary><b>pages/</b>: As páginas de <code>/docs</code> e <code>/redoc</code>.</summary>
<blockquote>

- [`docs.html`](../src/dummy_user_manager/api/pages/docs.html), [`oauth2-redirect.html`](../src/dummy_user_manager/api/pages/oauth2-redirect.html), [`redoc.html`](../src/dummy_user_manager/api/pages/redoc.html): Uma página pequena que carrega o Swagger UI ou o ReDoc, na versão exata.

</blockquote>
</details>

<details>
<summary><b>routes/</b>: Um arquivo por assunto. Uma rota chama um service e traduz os erros dele.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/routes/__init__.py): O que o pacote mostra aos outros.
- [`auth.py`](../src/dummy_user_manager/api/routes/auth.py): Login, refresh e logout.
- [`invites.py`](../src/dummy_user_manager/api/routes/invites.py): As rotas dos convites.
- [`personal_tokens.py`](../src/dummy_user_manager/api/routes/personal_tokens.py): As rotas dos tokens pessoais.
- [`users.py`](../src/dummy_user_manager/api/routes/users.py): As rotas dos usuários.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>clients/</b>: Chamadas a outros serviços.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/clients/__init__.py): O que o pacote mostra aos outros.
- [`pwned_passwords.py`](../src/dummy_user_manager/clients/pwned_passwords.py): Pergunta ao Pwned Passwords se uma senha vazou, sem contar qual.

</blockquote>
</details>

<details>
<summary><b>core/</b>: O que toda camada pode usar.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/core/__init__.py): O que o pacote mostra aos outros.
- [`config.py`](../src/dummy_user_manager/core/config.py): Cada configuração, o padrão e o erro dela.
- [`exceptions.py`](../src/dummy_user_manager/core/exceptions.py): Os erros do domínio, como "este é o último admin".

</blockquote>
</details>

<details>
<summary><b>db/</b>: Conexões, transações e migrations. As consultas ficam em <code>repositories/</code>.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/__init__.py): O que o pacote mostra aos outros.
- [`connection.py`](../src/dummy_user_manager/db/connection.py): Abre as conexões com o que a `DATABASE_URL` disser.
- [`copy.py`](../src/dummy_user_manager/db/copy.py): Copia um banco para o outro, e compara cada linha.
- [`database.py`](../src/dummy_user_manager/db/database.py): Empresta conexões, e roda uma transação de novo depois de um deadlock.
- [`migrate.py`](../src/dummy_user_manager/db/migrate.py): Roda as migrations, para cima e para baixo.
- [`mysql_ddl.py`](../src/dummy_user_manager/db/mysql_ddl.py): Deixa uma migration que parou no meio no MySQL rodar de novo.

<details>
<summary><b>engines/</b>: O que muda entre os dois bancos, e nada que eles compartilhem.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/engines/__init__.py): O que o pacote mostra aos outros.
- [`base.py`](../src/dummy_user_manager/db/engines/base.py): A lista do que muda.
- [`mysql.py`](../src/dummy_user_manager/db/engines/mysql.py): O que é só do MySQL.
- [`postgresql.py`](../src/dummy_user_manager/db/engines/postgresql.py): O que é só do PostgreSQL.

</blockquote>
</details>

<details>
<summary><b>migrations/</b>: Como as tabelas foram feitas, passo a passo.</summary>
<blockquote>

- [`env.py`](../src/dummy_user_manager/db/migrations/env.py): Como o Alembic se conecta, e a trava que faz as execuções se revezarem.
- [`script.py.mako`](../src/dummy_user_manager/db/migrations/script.py.mako): O modelo de uma migration nova.

<details>
<summary><b>versions/</b>: Um arquivo por passo. O que já foi lançado nunca muda.</summary>
<blockquote>

- [`0001_initial_schema.py`](../src/dummy_user_manager/db/migrations/versions/0001_initial_schema.py), [`0002_personal_access_tokens.py`](../src/dummy_user_manager/db/migrations/versions/0002_personal_access_tokens.py), [`0003_pending_users_and_invites.py`](../src/dummy_user_manager/db/migrations/versions/0003_pending_users_and_invites.py), [`0004_comments.py`](../src/dummy_user_manager/db/migrations/versions/0004_comments.py): A mudança do nome, para os dois bancos, com o caminho de volta.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>mcp_server/</b>: O servidor MCP. Um cliente da API: nunca abre o banco.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/mcp_server/__init__.py): O que o pacote mostra aos outros.
- [`api_client.py`](../src/dummy_user_manager/mcp_server/api_client.py): Chama a API com o token pessoal.
- [`config.py`](../src/dummy_user_manager/mcp_server/config.py): As configurações dele.
- [`confirmation.py`](../src/dummy_user_manager/mcp_server/confirmation.py): A pergunta que uma pessoa responde antes de uma mudança.
- [`http_service.py`](../src/dummy_user_manager/mcp_server/http_service.py): O mesmo servidor para várias pessoas, por HTTP.
- [`server.py`](../src/dummy_user_manager/mcp_server/server.py): O servidor e as tools que só leem.
- [`tool_calls.py`](../src/dummy_user_manager/mcp_server/tool_calls.py): Como uma tool chama a API, e o que pode voltar.
- [`write_tools.py`](../src/dummy_user_manager/mcp_server/write_tools.py): As tools que mudam usuários.

</blockquote>
</details>

<details>
<summary><b>repositories/</b>: O único lugar com as consultas. Nenhuma regra sobre quem pode o quê.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/repositories/__init__.py): O que o pacote mostra aos outros.
- [`invite_repository.py`](../src/dummy_user_manager/repositories/invite_repository.py): O SQL dos convites.
- [`personal_token_repository.py`](../src/dummy_user_manager/repositories/personal_token_repository.py): O SQL dos tokens pessoais.
- [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py): O SQL dos refresh tokens.
- [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py): O SQL dos usuários, com as travas.

</blockquote>
</details>

<details>
<summary><b>schemas/</b>: A forma do que entra e do que sai, e as regras de cada campo.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/schemas/__init__.py): O que o pacote mostra aos outros.
- [`common.py`](../src/dummy_user_manager/schemas/common.py): Saúde e erros.
- [`invite.py`](../src/dummy_user_manager/schemas/invite.py): Convites.
- [`personal_token.py`](../src/dummy_user_manager/schemas/personal_token.py): Tokens pessoais, e os escopos deles.
- [`user.py`](../src/dummy_user_manager/schemas/user.py): Usuários, e quais nomes, e-mails e senhas são válidos.

</blockquote>
</details>

<details>
<summary><b>services/</b>: As regras de negócio. Aqui não entra HTTP nem SQL.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/services/__init__.py): O que o pacote mostra aos outros.
- [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py): Login, refresh, logout, e quem está por trás de um token.
- [`invite_service.py`](../src/dummy_user_manager/services/invite_service.py): As regras dos convites.
- [`personal_token_service.py`](../src/dummy_user_manager/services/personal_token_service.py): As regras dos tokens pessoais.
- [`token_service.py`](../src/dummy_user_manager/services/token_service.py): Assina access tokens, e troca refresh tokens.
- [`user_service.py`](../src/dummy_user_manager/services/user_service.py): Usuários, senhas, o bloqueio e o último admin.

</blockquote>
</details>

<details>
<summary><b>utils/</b>: Pequenos ajudantes para o log.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/utils/__init__.py): O que o pacote mostra aos outros.
- [`describe_error.py`](../src/dummy_user_manager/utils/describe_error.py): Diz o que é um erro, sem o texto dele, que pode ter um segredo.
- [`loggable.py`](../src/dummy_user_manager/utils/loggable.py): Deixa um texto que veio de fora seguro para o log.
- [`setup_logger.py`](../src/dummy_user_manager/utils/setup_logger.py): Configura o log.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>tests/</b>: Os testes em Python, num PostgreSQL e num MySQL de verdade. Um arquivo por assunto.</summary>
<blockquote>

- [`__init__.py`](../tests/__init__.py): Faz da pasta um pacote Python.
- [`conftest.py`](../tests/conftest.py): O que os testes compartilham: os bancos, os usuários e um Pwned Passwords de mentira.
- [`test_api.py`](../tests/test_api.py): Quem pode chamar cada rota.
- [`test_breached_passwords.py`](../tests/test_breached_passwords.py): Senhas vazadas, e quando a checagem não responde.
- [`test_chart.py`](../tests/test_chart.py): O que o chart cria para cada escolha.
- [`test_check_site.py`](../tests/test_check_site.py): Um link quebrado do site é encontrado.
- [`test_compose.py`](../tests/test_compose.py): O que o Compose faz de cada `.env`.
- [`test_concurrency.py`](../tests/test_concurrency.py): Duas requisições ao mesmo tempo. Cada teste falha sem a sua trava.
- [`test_config.py`](../tests/test_config.py): As configurações e o log.
- [`test_contract.py`](../tests/test_contract.py): Toda requisição gravada, e como gravá-las de novo.
- [`test_data_dictionary.py`](../tests/test_data_dictionary.py): A página do modelo de dados contra o banco de verdade.
- [`test_database.py`](../tests/test_database.py): A `DATABASE_URL`, e a subida com um banco de verdade.
- [`test_engines.py`](../tests/test_engines.py): O que cada banco faz do seu jeito, com deadlocks e servidores mortos.
- [`test_errors.py`](../tests/test_errors.py): Os corpos dos erros, e a checagem de readiness.
- [`test_go_matches_python.py`](../tests/test_go_matches_python.py): A API em Go contra a em Python, em requisições quebradas aleatórias que nenhum caso conseguiria listar. Só com `--api go`.
- [`test_invites.py`](../tests/test_invites.py): Usuários sem senha, e convites.
- [`test_mcp_http.py`](../tests/test_mcp_http.py): O servidor MCP como serviço, com várias pessoas ao mesmo tempo.
- [`test_mcp_server.py`](../tests/test_mcp_server.py): As tools do MCP que leem.
- [`test_mcp_write_tools.py`](../tests/test_mcp_write_tools.py): As tools do MCP que mudam usuários, e a pergunta antes de cada mudança.
- [`test_middleware.py`](../tests/test_middleware.py): Os cabeçalhos de segurança e o limite de tamanho.
- [`test_migrate_db.py`](../tests/test_migrate_db.py): A cópia entre os bancos, nos dois sentidos.
- [`test_migrate_from_duckdb.py`](../tests/test_migrate_from_duckdb.py): A cópia de uma instalação 2.x.
- [`test_migrations.py`](../tests/test_migrations.py): Cada migration, para cima e para baixo, e várias ao mesmo tempo.
- [`test_personal_tokens.py`](../tests/test_personal_tokens.py): Tokens pessoais, e o que cada um pode em toda rota.
- [`test_pins.py`](../tests/test_pins.py): [Severino, o porteiro](xok.pt-BR.md#o-porteiro): uma versão escrita em dois lugares é igual nos dois.
- [`test_project_tree.py`](../tests/test_project_tree.py): Este mapa falha quando deve.
- [`test_properties.py`](../tests/test_properties.py): As regras de cada campo, com valores aleatórios.
- [`test_repository.py`](../tests/test_repository.py): O SQL e as travas de linha.
- [`test_schemas.py`](../tests/test_schemas.py): Quais nomes, e-mails e senhas são aceitos.
- [`test_scripts.py`](../tests/test_scripts.py): Os comandos.
- [`test_service.py`](../tests/test_service.py): As regras dos usuários, e o bloqueio.
- [`test_service_roles.py`](../tests/test_service_roles.py): Os papéis, e o último admin.
- [`test_switch_database.py`](../tests/test_switch_database.py): O script que troca de banco, falhando em cada passo.
- [`test_tokens.py`](../tests/test_tokens.py): Access e refresh tokens, e o roubado.
- [`tls.py`](../tests/tls.py): Cria certificados na hora, para não haver nenhum no repositório.

</blockquote>
</details>
