# Using it as a template

**English** · [Português (Brasil)](template.pt-BR.md) · [Español (Latinoamérica)](template.es-419.md)

This repository is a GitHub template: **Use this template** creates a new repository with its files
and none of its history. The code names no owner: CI publishes the images to
`ghcr.io/<owner>/<repo>` (Python), `-go` and `-mcp`, and the chart to `oci://ghcr.io/<owner>/charts`, both taken from the
repository it runs in, and the Helm chart has no default image. A few files do name the
maintainer, though. In your new repository:

- [ ] **Funding:** `.github/FUNDING.yml` points to the maintainer's GitHub Sponsors. Put your own
  account there or delete the file, and do the same with the [Support and license](../README.md#support-and-license) section.
- [ ] **Links and commands:** in the README, in its three languages, the badges, the `git clone`, the address of the site, the chart
  (`oci://ghcr.io/nielsencampos/...`) and the image of the MCP server are this project's: put yours. Then look for `nielsencampos` in `docs/`.
- [ ] **The texts that tell our story:** `docs/xok.md`, `docs/adr/` and the known limits, in `docs/architecture.md`, are about this project.
  Keep them as examples, or delete them. CI compares the three languages, the links and the [map](tree.md), so it tells you what was left behind.
- [ ] **License and security contact:** replace the copyright line in `LICENSE`. `SECURITY.md` and its
  two translations send people to GitHub's private report, which a new repository may have off: turn on private
  vulnerability reporting in its security settings, or write a contact there.
- [ ] **Secrets:** generate your own `JWT_SECRET_KEY` for each environment (at least 32
  characters), never one from an example:

  ```bash
  uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- [ ] **Pwned Passwords User-Agent:** there is nothing to set. The breached password check sends
  the installed package's name and version (`dummy-user-manager/<version>`). To have it name your
  project, rename the distribution (`name` in `pyproject.toml`) and the
  `src/dummy_user_manager` package too, since the name is looked up through the package, then run
  `uv lock`; or change `default_user_agent()` in `clients/pwned_passwords.py`.
- [ ] **GHCR publishing:** keep GitHub Actions enabled. The jobs that publish ask for
  `packages: write` themselves, so the default read-only token permission is enough; in an
  organization, its policy must allow Actions to publish packages. The first push creates the images
  and the chart as private packages: make them public in each package's settings, or give the
  cluster a pull secret (`imagePullSecrets` in the chart's values).
- [ ] **Image repository:** when you install the chart from your copy, set `image.repository` to
  your image (`ghcr.io/<owner>/<repo>`); the chart refuses to render without it. The chart that CI
  publishes already has it set. Docker Compose builds and tags a local image, so it needs no change. To install from the folder, with no chart on GHCR:

  ```bash
  helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
    --set image.repository=ghcr.io/<owner>/<repo> --set auth.existingSecret=dum-api --wait
  ```

- [ ] **Versions:** the version lives in `pyproject.toml`, the FastAPI app in `main.py`, and the
  chart's `version` and `appVersion` in `charts/dummy-user-manager/Chart.yaml`. Reset them
  together if you want to start your own numbering (and run `uv lock`), with the version in the commands of the README and of `docs/`: the release tag (`vX.Y.Z`) must
  match the chart, or CI refuses to publish it.
- [ ] **GitHub settings:** `infra/github/terraform.tfvars` holds this repository's owner, name,
  description, homepage and topics, and `is_template = true`; put yours, and delete the
  `main_ruleset_id` line unless your default branch already has a ruleset (then put its ID), and the
  `import_pages` line unless GitHub Pages is already on. Check
  `main.tf` too: it mirrors this repository (public, wiki, discussions and every merge method on).
  Run `terraform plan`, review it, and only then `terraform apply` (see
  [GitHub settings](infrastructure.md#github-settings-infragithub)). Not using it? Delete `infra/github/` and its
  lines in `ci.yml` and `dependabot.yml`.
- [ ] **Site:** `site/` makes a site from the docs, and a release publishes it on GitHub Pages, which has to be on. Not using
  it? Delete `site/`, `scripts/check_site.py` with its test, what `tests/test_pins.py` says about the site, its jobs in `ci.yml` (`site` and `site-release`), and its lines in
  `dependabot.yml` and `infra/github/`.
- [ ] **Dependabot:** `.github/dependabot.yml` opens weekly grouped updates for uv, Go, GitHub Actions,
  the Docker images, the Helm chart, the Terraform providers and the site; keep it, change the schedule, or
  remove what you do not use. No `CODEOWNERS` file ships; add one if you want required reviewers.
- [ ] **History:** `docs/releases/` and the `docs/qa/qa-v*.png` reports belong to this project's
  releases. Keep them as examples, or remove them, with the picture in [Quality](quality.md#qa).
