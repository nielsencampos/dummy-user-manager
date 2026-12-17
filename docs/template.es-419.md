# Usarlo como plantilla

[English](template.md) · [Português (Brasil)](template.pt-BR.md) · **Español (Latinoamérica)**

Este repositorio es una plantilla de GitHub: **Use this template** crea un repositorio nuevo con sus
archivos y nada de su historial. El código no nombra a ningún dueño: el CI publica las imágenes en
`ghcr.io/<owner>/<repo>` (Python), `-go` y `-mcp`, y el chart en `oci://ghcr.io/<owner>/charts`, ambos tomados del repositorio
en el que se ejecuta, y el chart de Helm no tiene una imagen por defecto. Aun así, algunos archivos
nombran a quien mantiene este proyecto. En tu repositorio nuevo:

- [ ] **Patrocinio:** `.github/FUNDING.yml` apunta al GitHub Sponsors de este proyecto. Pon ahí tu
  propia cuenta o borra el archivo, y haz lo mismo con la sección [Apoyo y licencia](../README.es-419.md#apoyo-y-licencia).
- [ ] **Enlaces y comandos:** en los tres idiomas del README, los badges, el `git clone`, la dirección del sitio, el chart
  (`oci://ghcr.io/nielsencampos/...`) y la imagen del servidor MCP son de este proyecto: pon los tuyos. Después busca `nielsencampos` en `docs/`.
- [ ] **Los textos que cuentan nuestra historia:** `docs/xok.md`, `docs/adr/` y los límites conocidos, en `docs/architecture.md`, hablan de este proyecto.
  Consérvalos como ejemplo o bórralos. El CI compara los tres idiomas, los enlaces y el [mapa](tree.es-419.md), así que te avisa de lo que quedó atrás.
- [ ] **Licencia y contacto de seguridad:** reemplaza la línea de copyright en `LICENSE`.
  `SECURITY.md` y sus dos traducciones
  envían a las personas al reporte privado de GitHub, que un repositorio nuevo puede tener apagado: activa
  private vulnerability reporting en su configuración de seguridad, o escribe ahí un contacto.
- [ ] **Secretos:** genera tu propia `JWT_SECRET_KEY` para cada entorno (al menos 32 caracteres),
  nunca una tomada de un ejemplo:

  ```bash
  uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- [ ] **`User-Agent` de Pwned Passwords:** no hay nada que configurar. La verificación de contraseñas
  filtradas envía el nombre y la versión del paquete instalado (`dummy-user-manager/<version>`). Para
  que nombre a tu proyecto, cambia el nombre de la distribución (`name` en `pyproject.toml`) y
  también el del paquete `src/dummy_user_manager`, ya que el nombre se busca a través del paquete, y
  luego ejecuta `uv lock`; o cambia `default_user_agent()` en `clients/pwned_passwords.py`.
- [ ] **Publicación en GHCR:** deja GitHub Actions activado. Los jobs que publican piden
  `packages: write` por su cuenta, así que basta con el permiso por defecto del token, de solo
  lectura; en una organización, su política debe permitir que Actions publique paquetes. El primer
  push crea las imágenes y el chart como paquetes privados: hazlos públicos en la configuración de cada
  paquete o dale al clúster un pull secret (`imagePullSecrets` en los values del chart).
- [ ] **Repositorio de la imagen:** cuando instales el chart desde tu copia, define
  `image.repository` con tu imagen (`ghcr.io/<owner>/<repo>`); sin ese valor, el chart se niega a
  renderizar. El chart que publica el CI ya lo trae definido. Docker Compose construye y etiqueta una
  imagen local, así que no necesita cambios. Para instalar desde la carpeta, sin un chart en GHCR:

  ```bash
  helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
    --set image.repository=ghcr.io/<owner>/<repo> --set auth.existingSecret=dum-api --wait
  ```

- [ ] **Versiones:** la versión está en `pyproject.toml`, en la app FastAPI de `main.py` y en
  `version` y `appVersion` de `charts/dummy-user-manager/Chart.yaml`. Reinícialas juntas si quieres
  empezar tu propia numeración (y ejecuta `uv lock`), con la versión en los comandos del README y de `docs/`: el tag del release (`vX.Y.Z`) debe coincidir
  con el chart, o el CI se niega a publicarlo.
- [ ] **Configuración de GitHub:** `infra/github/terraform.tfvars` tiene el dueño, el nombre, la
  descripción, la página web y los topics de este repositorio, además de `is_template = true`; pon
  los tuyos y borra la línea de `main_ruleset_id`, salvo que tu branch por defecto ya tenga un ruleset (en ese
  caso, pon su ID), y la de `import_pages`, salvo que GitHub Pages ya esté activado. Revisa también `main.tf`: refleja este repositorio (público, con wiki,
  discussions y todos los métodos de merge activados). Ejecuta `terraform plan`, revísalo y solo
  entonces ejecuta `terraform apply` (consulta
  [Configuración de GitHub](infrastructure.es-419.md#configuración-de-github-infragithub)). ¿No lo vas a usar? Borra
  `infra/github/` y sus líneas en `ci.yml` y `dependabot.yml`.
- [ ] **Sitio:** `site/` arma un sitio a partir de la documentación, y un release lo publica en GitHub Pages, que tiene que estar
  activado. ¿No lo vas a usar? Borra `site/`, `scripts/check_site.py` con su prueba, lo que `tests/test_pins.py` dice del sitio, sus jobs en `ci.yml` (`site` y
  `site-release`) y sus líneas en `infra/github/` y `dependabot.yml`.
- [ ] **Dependabot:** `.github/dependabot.yml` abre actualizaciones semanales agrupadas para uv, Go,
  GitHub Actions, las imágenes de Docker, el chart de Helm, los providers de Terraform y el sitio; déjalo así,
  cambia la frecuencia o quita lo que no uses. No viene ningún archivo `CODEOWNERS`; agrega uno si
  quieres revisores obligatorios.
- [ ] **Historial:** `docs/releases/` y los reportes `docs/qa/qa-v*.png` pertenecen a los releases de
  este proyecto. Consérvalos como ejemplos o bórralos, con la imagen en [Calidad](quality.es-419.md#qa).
