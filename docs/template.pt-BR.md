# Usando como template

[English](template.md) · **Português (Brasil)** · [Español (Latinoamérica)](template.es-419.md)

Este repositório é um template do GitHub: o **Use this template** cria um repositório novo com os
arquivos dele e nada do histórico. O código não cita nenhum dono: o CI publica as imagens em
`ghcr.io/<owner>/<repo>` (Python), `-go` e `-mcp`, e o chart em `oci://ghcr.io/<owner>/charts`, ambos tirados do repositório
onde ele roda, e o chart Helm não tem imagem padrão. Mas alguns arquivos citam o mantenedor. No
seu repositório novo:

- [ ] **Patrocínio:** o `.github/FUNDING.yml` aponta para o GitHub Sponsors do mantenedor. Coloque
  a sua conta nele ou apague o arquivo, e faça o mesmo com a seção [Apoio e licença](../README.pt-BR.md#apoio-e-licença).
- [ ] **Links e comandos:** nos três idiomas do README, os badges, o `git clone`, o endereço do site, o chart
  (`oci://ghcr.io/nielsencampos/...`) e a imagem do servidor MCP são deste projeto; troque pelos seus. Fora dele, procure por `nielsencampos` em `docs/`.
- [ ] **Textos que contam a nossa história:** o `docs/xok.md`, o `docs/adr/` e os limites conhecidos, em `docs/architecture.md`, falam deste projeto.
  Mantenha-os como exemplo ou apague-os. O CI compara as três línguas, os links e o [mapa](tree.pt-BR.md), então ele avisa o que ficou para trás.
- [ ] **Licença e contato de segurança:** troque a linha de copyright do `LICENSE`. O `SECURITY.md`
  e as duas traduções dele mandam as pessoas para o relato privado do GitHub, que um repositório novo pode ter desligado: ative o private
  vulnerability reporting nas configurações de segurança dele, ou escreva ali um contato.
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
  uma imagem local, então não precisa de mudança. Para instalar direto da pasta, sem o GHCR do chart:

  ```bash
  helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
    --set image.repository=ghcr.io/<owner>/<repo> --set auth.existingSecret=dum-api --wait
  ```

- [ ] **Versões:** a versão fica no `pyproject.toml`, na aplicação FastAPI do `main.py` e no `version` e
  no `appVersion` do `charts/dummy-user-manager/Chart.yaml`. Redefina todas juntas se quiser começar a
  sua própria numeração (e rode `uv lock`), com a versão nos comandos do README e de `docs/`: a tag da release (`vX.Y.Z`) precisa bater com o chart,
  senão o CI se recusa a publicá-la.
- [ ] **Configurações do GitHub:** o `infra/github/terraform.tfvars` tem o dono, o nome, a
  descrição, a homepage e os topics deste repositório, e `is_template = true`; coloque os seus, e
  apague a linha do `main_ruleset_id`, exceto se a sua branch padrão já tiver um ruleset (aí
  coloque o id dele), e a do `import_pages`, exceto se o GitHub Pages já estiver ligado. Olhe o `main.tf` também: ele espelha este repositório (público, com wiki,
  discussions e todos os métodos de merge ligados). Rode `terraform plan`, revise e só depois rode
  `terraform apply` (veja [Configurações do GitHub](infrastructure.pt-BR.md#configurações-do-github-infragithub)). Não vai
  usar? Apague o `infra/github/` e as linhas dele no `ci.yml` e no `dependabot.yml`.
- [ ] **Site:** o `site/` monta um site a partir da documentação, e cada release o leva ao GitHub Pages, que precisa estar
  ligado. Não vai usar? Apague o `site/`, o `scripts/check_site.py` com o teste dele, o que o `tests/test_pins.py` diz do site, os jobs no `ci.yml` (`site` e
  `site-release`) e as linhas dele no `dependabot.yml` e no `infra/github/`.
- [ ] **Dependabot:** o `.github/dependabot.yml` abre atualizações semanais agrupadas para o uv, o Go, o
  GitHub Actions, as imagens Docker, o chart Helm, os providers do Terraform e o site; mantenha, mude a
  frequência ou tire o que você não usa. Nenhum arquivo `CODEOWNERS` vem junto; crie um se quiser
  revisores obrigatórios.
- [ ] **Histórico:** o `docs/releases/` e os relatórios `docs/qa/qa-v*.png` são das releases deste
  projeto. Mantenha-os como exemplo, ou apague-os, com a imagem em [Qualidade](quality.pt-BR.md#qa).
