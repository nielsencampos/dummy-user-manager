<p align="center">
  <img src="assets/logo.svg" alt="Logo de Dummy User Manager: un pato con corbata, con el nombre del proyecto y las tecnologías que usa" width="640">
</p>

# Dummy User Manager

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · **Español (Latinoamérica)**

> Una API pequeña de gestión de usuarios, construida con exageración y a propósito: FastAPI, PostgreSQL, Helm y Terraform, en Python 3.13+.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 19](https://img.shields.io/badge/PostgreSQL-19-336791.svg)](https://www.postgresql.org/)
[![Chart de Helm](https://img.shields.io/badge/Helm-chart-0F1689?logo=helm&logoColor=white)](#ejecutar-en-kubernetes)
[![Terraform](https://img.shields.io/badge/Terraform-kind-844FBA?logo=terraform&logoColor=white)](#infraestructura-como-código)
[![MCP de solo lectura](https://img.shields.io/badge/MCP-read--only-555555)](#servidor-mcp)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## ¿Qué es esto?

Dummy User Manager es una API de gestión de usuarios con dos tablas y quince endpoints, envuelta en
todo lo que se espera de un servicio en producción: access tokens JWT y refresh tokens rotativos,
roles de admin y de usuario, un bloqueo de login que no revela qué cuentas existen, una verificación
de contraseñas filtradas, PostgreSQL con migraciones de Alembic, un chart de Helm con hardening,
Terraform para un clúster local, NetworkPolicies probadas en lugar de supuestas y un servidor MCP de
solo lectura. Es mucho más de lo que necesitan unas decenas de usuarios: es
[exagerado a propósito](#por-qué-esto-es-exagerado-a-propósito).

El código en sí sigue siendo pequeño y fácil de leer. Las rutas llaman a los servicios, los servicios
llaman a los repositorios y los repositorios ejecutan SQL parametrizado en PostgreSQL. Sin ORM, sin
abstracciones ocultas.

También es una plantilla de GitHub: [Usar esta plantilla](#usar-esta-plantilla) enumera lo que hay
que cambiar en un repositorio creado a partir de ella.

> Elegí un dominio simple a propósito, para que las decisiones de ingeniería sean más fáciles de examinar. El objetivo del proyecto no es la complejidad del negocio, sino mostrar una implementación limpia, un diseño moderno de API en Python, contenedores, pruebas y un proyecto listo para el deploy.

### Contenido

- [Características](#características) · [Tecnologías](#tecnologías) · [Estructura del proyecto](#estructura-del-proyecto)
- [Primeros pasos](#primeros-pasos): en tu máquina, con Docker, en Kubernetes, actualizar desde 2.x
- [Usar esta plantilla](#usar-esta-plantilla)
- [Referencia de la API](#referencia-de-la-api) · [Modelo de datos](#modelo-de-datos) · [Configuración](#configuración)
- [Calidad del código](#calidad-del-código) · [Arquitectura](#arquitectura) · [Scripts de línea de comandos](#scripts-de-línea-de-comandos)
- [Servidor MCP](#servidor-mcp) · [Infraestructura como código](#infraestructura-como-código)
- [Por qué esto es exagerado (a propósito)](#por-qué-esto-es-exagerado-a-propósito) · [Seguridad](#seguridad) ·
  [QA](#qa-1)

---

## Características

- **Ciclo CRUD completo**: crear, consultar, actualizar, inactivar, reactivar, desbloquear y eliminar usuarios
- **OAuth2 + JWT**: flujo de contraseña en `/auth/token` (funciona con el botón **Authorize** de Swagger), access tokens de corta duración, refresh tokens rotativos con detección de reutilización, y logout
- **Roles**: `admin` gestiona a todos los usuarios; `user` solo consulta y edita su propio perfil y cambia su propia contraseña; el último admin activo no se puede quitar
- **Bloqueo por intentos**: cuenta los intentos fallidos y bloquea al usuario después de N fallas seguidas, con el mismo `401` para un email desconocido, así que no se puede averiguar qué cuentas existen
- **Verificación de contraseñas filtradas**: cada contraseña nueva se consulta en Pwned Passwords, de Have I Been Pwned, con k-anonimato (solo salen 5 caracteres de su SHA-1) y se rechaza cuando aparece en una filtración
- **Reactivación y desbloqueo**: endpoints dedicados para recuperar usuarios inactivados por un administrador o bloqueados en el login
- **Paginación y filtros**: listado de usuarios con limit/offset y filtros opcionales por nombre, email y estado
- **Validación de entradas y manejo de errores**: 400, 401, 403, 404, 409 y 422, todos cubiertos
- **Encabezados de seguridad**: `nosniff`, `X-Frame-Options`, `Referrer-Policy`, una CSP estricta en las respuestas JSON y `no-store` en `/auth` y `/users`
- **Logs estructurados**: loguru con rotación de archivos por fecha y hora y nivel configurable por variable de entorno
- **Swagger UI**: documentación interactiva de la API en `/docs`, sin configuración adicional
- **Docker**: `Dockerfile` (sin root, imágenes base fijadas por digest) y `docker-compose.yml` con PostgreSQL y las migraciones
- **PostgreSQL con migraciones**: un pool de conexiones, SQL directo y parametrizado, una clave foránea con cascada, bloqueos de fila donde dos solicitudes compiten, y migraciones de Alembic (`uv run migrate`)
- **Chart de Helm**: un deployment con hardening y dos réplicas (Pod Security `restricted`) que migra en un init container, un PodDisruptionBudget, NetworkPolicies y, a elección, un StatefulSet de PostgreSQL en el clúster o una base de datos externa (URL y CA desde Secrets, `sslmode=verify-full`); se publica en GHCR como chart OCI en cada release
- **Terraform y una red probada**: un clúster de kind desechable en `infra/local/` y un script que demuestra que las NetworkPolicies bloquean lo que deben, en los dos modos de base de datos
- **Configuración de GitHub como código**: la configuración del repositorio, las funciones de seguridad y el ruleset que protege `main` están en `infra/github/`, importados de lo que GitHub ya tiene y aplicados solo por la persona que mantiene el proyecto
- **Pruebas**: pytest contra un PostgreSQL real (testcontainers), propiedades con Hypothesis, condiciones de carrera comprobadas con bloqueos de fila reales, un mínimo de 95% de cobertura de ramas y una suite de QA con Playwright para los releases
- **CI/CD**: pipeline de GitHub Actions en Python 3.13 y en el Python de la imagen, con lint, formato, ortografía, verificación de tipos, pruebas, lint y validación de esquemas de Helm, verificaciones de Terraform, revisión gramatical de la documentación y push de la imagen a GHCR (el SHA del commit desde `main`; la versión desde los tags `v*`; nunca `latest`)
- **Hooks de pre-commit**: codespell, ruff, pyright y verificaciones básicas de los archivos
- **Documentación trilingüe**: en inglés, portugués de Brasil y español latinoamericano, revisada con LanguageTool y con un script que compara la estructura y los enlaces
- **Scripts de línea de comandos**: `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean` y `uv run migrate-from-duckdb`, registrados como entry points del proyecto
- **Servidor MCP**: un [servidor MCP](#servidor-mcp) opcional y de solo lectura, para que Claude consulte usuarios a través de la API

---

## Tecnologías

| Capa | Tecnología |
|---|---|
| Lenguaje | Python 3.13+ |
| Gestor de paquetes | [uv](https://github.com/astral-sh/uv) |
| Framework web | FastAPI |
| Base de datos | PostgreSQL 19 (psycopg 3 y su pool de conexiones) |
| Migraciones | Alembic |
| Validación | Pydantic v2 |
| Hash de contraseñas | bcrypt |
| Tokens | PyJWT (HS256) |
| Logs | loguru |
| Pruebas | pytest + testcontainers, Hypothesis, Playwright (QA) |
| Lint | ruff |
| Verificación de tipos | pyright |
| Contenedores | Docker + Kubernetes (Helm) |
| Infraestructura como código | Terraform + kind, Terraform + el provider de GitHub |
| Integración con IA | Servidor MCP (el SDK `mcp`, opcional) |

---

## Estructura del proyecto

```
src/
  dummy_user_manager/
    main.py                  # FastAPI app, lifespan (settings check, pool, first admin)
    api/
      dependencies.py        # connection from the pool, services, current user, admin guard
      routes/
        users.py             # HTTP route handlers for /users
        auth.py              # HTTP route handlers for /auth
    schemas/
      user.py                # Pydantic request/response models
    services/
      user_service.py        # User rules: hashing, lockout, roles, last admin
      token_service.py       # JWT access tokens, refresh token rotation and revocation
      auth_service.py        # login, refresh, logout, current user
    clients/
      pwned_passwords.py     # Pwned Passwords range API (breached password check)
    repositories/
      user_repository.py     # SQL on users
      token_repository.py    # SQL on refresh_tokens (rotation under a row lock)
    db/
      connection.py          # connection pool, script connections, wait for the database
      migrate.py             # runs the Alembic migrations
      migrations/            # Alembic env.py and versions/ (the schema)
    core/
      config.py              # database URL, token settings, breach check mode, first admin
      exceptions.py          # Domain exceptions
    utils/
      setup_logger.py        # loguru configuration
    _scripts/
      serve.py               # Uvicorn entry point (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # Seed 26 dummy users (A-Z)
      create_admin.py        # Create an admin (uv run create-admin)
      clean.py               # Clean caches and logs
      migrate_from_duckdb.py # one-off copy of a 2.x DuckDB file (uv run migrate-from-duckdb)
      mcp_server.py          # MCP server entry point (uv run --extra mcp mcp-server)
    mcp_server/
      config.py              # DUM_API_* settings
      api_client.py          # HTTP client of the API: sign-in, refresh, errors
      server.py              # the read-only MCP tools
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
  test_config.py             # settings and the logger
  test_scripts.py            # the CLI entry points
  test_properties.py         # Hypothesis properties of the validators
  test_database.py           # DATABASE_URL and the lifespan on a real pool
  test_migrations.py         # Alembic round trip and the schema
  test_migrate_from_duckdb.py
  test_pins.py               # the PostgreSQL image is pinned the same everywhere
qa/
  conftest.py                # throwaway PostgreSQL, migrate, then the API; writes the report
  report.py                  # renders the QA report (HTML and PNG)
  test_api_qa.py             # end-to-end checks over HTTP
  test_swagger_qa.py         # Swagger UI's Authorize flow in a browser
docker/
  Dockerfile
  docker-compose.yml
charts/
  dummy-user-manager/        # the Helm chart: the only Kubernetes source
    Chart.yaml
    values.yaml              # every setting, commented
    values.schema.json       # validates the values
    templates/               # API, PostgreSQL (local mode), NetworkPolicies, PDB, NOTES
infra/
  local/
    cluster/                 # kind cluster for testing the chart (Terraform)
    app/                     # installs the chart on it, either database mode (Terraform)
  github/                    # the repository's settings and the main branch's ruleset (Terraform)
scripts/
  k8s_netpol_check.sh        # tests the NetworkPolicies on a kind cluster, both modes
  languagetool.sh            # local LanguageTool server for the docs check
  check_text.py              # grammar and spelling of the docs (en, pt-BR and es-419)
  check_docs.py              # links, anchors and the same structure in every language
  text_check.toml            # what the docs check allows
alembic.ini                  # for `uv run alembic revision` during development
docs/
  SESSION_PROMPT.md          # prompt to start a session with an AI assistant
  releases/                  # release notes
  qa-v*.png                  # QA reports of past releases
.github/
  workflows/
    ci.yml                   # lint, tests, Helm, Terraform, docs; publishes image and chart
    netpol.yml               # the network policy check, on demand
  dependabot.yml             # weekly dependency updates
  FUNDING.yml                # the maintainer's GitHub Sponsors
```

---

## Primeros pasos

### Requisitos previos

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker, para PostgreSQL (o cualquier PostgreSQL 19 al que tengas acceso) y para las pruebas

### Ejecutar en tu máquina

```bash
# Clone and install
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Configure: copy the example and set JWT_SECRET_KEY and POSTGRES_PASSWORD (DATABASE_URL is
# built from it)
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

# Start PostgreSQL (the compose service, on 127.0.0.1:5432)
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres

# Create the schema (Alembic); run it again after every upgrade
uv run --env-file .env migrate

# Create the first admin (asks for name, email and password)
uv run --env-file .env create-admin

# Start the API (it reads .env by itself)
uv run serve

# Seed 26 dummy users (optional)
uv run --env-file .env seed
```

La API estará disponible en `http://localhost:8000`.
La documentación interactiva (Swagger UI) está en `http://localhost:8000/docs`: haz clic en
**Authorize** e inicia sesión con el email del admin (en el campo `username`) y su contraseña.

La API se niega a arrancar si `DATABASE_URL` no está definida o si `JWT_SECRET_KEY` tiene menos de 32
caracteres. No crea el esquema: de eso se encarga `uv run migrate`. En lugar de usar
`uv run create-admin`, puedes definir `ADMIN_NAME`, `ADMIN_EMAIL` y `ADMIN_PASSWORD`: el admin se
crea al arrancar la API cuando todavía no existe ninguno.

### Ejecutar con Docker

```bash
cp .env.example .env   # set JWT_SECRET_KEY, POSTGRES_PASSWORD and the ADMIN_* variables
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Compose levanta PostgreSQL (con los datos en el volumen con nombre `pgdata`), ejecuta `migrate`
cuando la base de datos está lista y después arranca la API. `--env-file .env` es necesario: Compose
arma la `DATABASE_URL` de los contenedores a partir de `POSTGRES_PASSWORD`, el único lugar donde se
escribe la contraseña, y sin esa opción buscaría `docker/.env`.

### Ejecutar en Kubernetes

El chart de Helm en `charts/dummy-user-manager` es la única fuente para Kubernetes (reemplazó a los
manifiestos de `k8s/`). Cada value está comentado en su `values.yaml`, y `values.schema.json` rechaza
un error de escritura o un tipo incorrecto. Requiere Helm 3.8 o posterior.

```bash
# The namespace, labeled to enforce the Pod Security "restricted" profile (a chart does not own
# its namespace)
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# From the chart each release publishes to GHCR (it already points at that repository's image)
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager

# Or from this repository: image.repository has no default, so a project made from the template
# never pulls someone else's image
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager

# The next steps (rollout, port-forward, first admin) are printed by the chart's NOTES
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

El tag de la imagen es, por defecto, el `appVersion` del chart (`image.tag` para cambiarlo,
`image.digest` para fijarla también por contenido); el chart rechaza `latest`. El init container de
cada pod ejecuta las migraciones antes de que arranque la API, las dos réplicas se reemplazan de a
una (`maxUnavailable: 0`) y un PodDisruptionBudget (`minAvailable: 1`) mantiene una en pie durante el
drain de un nodo. Los pods de la API no guardan nada: sus archivos de log son de cada pod, y los logs
que importan salen por stdout (`kubectl -n dummy-user-manager logs deploy/dummy-user-manager`).

**El primer admin:** pon `ADMIN_NAME`, `ADMIN_EMAIL` y `ADMIN_PASSWORD` en el Secret que indica
`auth.existingSecret` (junto a `JWT_SECRET_KEY`), y la API lo crea al arrancar; o ejecuta
`create-admin` en un pod, como muestran las NOTES.

#### Base de datos en el clúster (`database.mode=local`, el valor por defecto)

El chart ejecuta PostgreSQL como un StatefulSet de una réplica con la imagen oficial (fijada por tag
y digest), un PersistentVolumeClaim de 1Gi en la StorageClass por defecto del clúster
(`postgresql.persistence`), un headless Service y su propia NetworkPolicy. En un clúster sin
StorageClass por defecto, el claim se queda en `Pending`. El claim sobrevive a `helm uninstall`;
borrar el namespace lo borra, y los datos con él.

Su contraseña y la `JWT_SECRET_KEY` de la API se generan en la primera instalación y se vuelven a
leer con `lookup` en cada actualización, así que nunca cambian. El Secret de PostgreSQL también se
conserva al desinstalar, porque el volumen de datos se inicializó con esa contraseña. **`lookup` no
funciona con `helm template` ni con Argo CD**, que renderizan sin un clúster: ahí, cada renderizado
generaría secretos nuevos. Créalos tú y pasa sus nombres:

```bash
kubectl -n dummy-user-manager create secret generic dum-postgres \
  --from-literal=postgres-password="$(python -c 'import secrets; print(secrets.token_hex(24))')"
kubectl -n dummy-user-manager create secret generic dum-api \
  --from-literal=JWT_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"

helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set postgresql.auth.existingSecret=dum-postgres \
  --set auth.existingSecret=dum-api
```

La contraseña entra en `DATABASE_URL` tal cual, así que usa solo letras y dígitos. Una instancia, sin
réplicas, sin failover, sin respaldos: suficiente para una demo. Para tener PostgreSQL en el clúster
en producción, usa un operador como [CloudNativePG](https://cloudnative-pg.io/) (réplicas, failover,
respaldos, TLS) y conéctate a él con `database.mode=external`; el chart no lo instala por ti.

#### Base de datos externa (`database.mode=external`)

Para un PostgreSQL administrado, CloudNativePG o cualquier base de datos fuera del chart. No se
renderiza ningún objeto de PostgreSQL; la URL viene de un Secret (nunca de los values) y, si falta,
el chart falla de inmediato:

```bash
# The whole URL, in a Secret (key database-url by default: externalDatabase.existingSecretKey)
kubectl -n dummy-user-manager create secret generic dum-database \
  --from-literal=database-url='postgresql://dum:<password>@db.example.com:5432/dummy_user_manager'
# The CA that signed the server's certificate (key ca.crt by default: externalDatabase.tls.caKey)
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set database.mode=external \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **TLS:** con `externalDatabase.tls.existingSecret`, la CA se monta en modo de solo lectura y libpq
  se conecta con `sslmode=verify-full` (`PGSSLMODE` y `PGSSLROOTCERT`, para la API y las
  migraciones): la conexión va cifrada y el nombre de host de la URL debe coincidir con el
  certificado del servidor. No pongas `sslmode` en la URL, porque tendría prioridad. Sin una CA, vale
  el `sslmode` de la propia URL, que quizás no verifique el servidor: sirve para una prueba, no para
  producción.
- **Red:** la NetworkPolicy de la API permite TCP 5432 (`externalDatabase.port`) solo hacia
  `externalDatabase.cidrs`, obligatorio mientras `networkPolicy.enabled` esté activo. Una
  NetworkPolicy filtra por IP, nunca por nombre de host: para una base de datos administrada cuya
  dirección puede cambiar, indica su subred o usa un plugin de red con políticas por FQDN (consulta
  [Seguridad](#seguridad)).

#### Actualizar desde los manifiestos sueltos (`k8s/`)

`helm install` no adopta objetos creados con `kubectl apply`, y los selectores de labels cambiaron (a
los labels estándar `app.kubernetes.io/*`), así que primero se van los objetos viejos. Los datos y
los secretos se quedan: el StatefulSet del chart, con el release llamado `dummy-user-manager`, usa el
mismo volumen `data-dummy-user-manager-postgres-0`.

```bash
# Everything but the Secrets and the PostgreSQL volume (a StatefulSet leaves its claims behind)
kubectl -n dummy-user-manager delete deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# The same release name, and the old Secrets: same password, same JWT key (nobody is signed out).
# The chart builds DATABASE_URL itself; the old Secret's one is overridden.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

La API queda fuera de servicio entre el borrado y el rollout. El namespace conserva sus labels de Pod
Security.

### Actualizar desde 2.x

La versión 3.0.0 reemplaza DuckDB por PostgreSQL. Nada se migra solo:

1. **Configuración:** `DB_PATH` ya no existe; define `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). En Kubernetes, el chart de Helm la construye
   (base de datos en el clúster) o la lee de un Secret (base de datos externa): consulta
   [Ejecutar en Kubernetes](#ejecutar-en-kubernetes).
2. **Esquema:** la API ya no crea tablas al arrancar. Ejecuta `uv run migrate` (Alembic) antes de
   levantarla y después de cada actualización; Compose y el init container de Kubernetes lo hacen
   por ti.
3. **Datos:** copia los usuarios y los refresh tokens de tu archivo DuckDB, una sola vez, a la base
   de datos ya migrada. Se conservan los IDs, los hashes de las contraseñas y las sesiones, y
   ejecutarlo de nuevo no duplica nada:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   En Kubernetes, el archivo DuckDB estaba en el claim `dummy-user-manager-data` (2.0.0) o, antes de
   eso, en el `hostPath` del nodo: cópialo hacia afuera (`kubectl cp` desde un pod que lo monte) y
   ejecuta el comando en tu máquina, con un port-forward a PostgreSQL. Los claims viejos
   `dummy-user-manager-data` y `dummy-user-manager-logs` ya no se usan: bórralos cuando hayas
   revisado la copia.
4. **Red:** la NetworkPolicy de la API ahora permite la salida hacia los pods de PostgreSQL en el
   puerto 5432, además del DNS y del HTTPS de la verificación de contraseñas filtradas; PostgreSQL
   tiene su propia política.
5. **Tags de la imagen:** el CI ya no publica `latest`; fija una versión (`:3.0.0`).
6. **Kubernetes:** los manifiestos de `k8s/` se convirtieron en un chart de Helm; consulta
   [Actualizar desde los manifiestos sueltos](#actualizar-desde-los-manifiestos-sueltos-k8s).

---

## Usar esta plantilla

Este repositorio es una plantilla de GitHub: **Use this template** crea un repositorio nuevo con sus
archivos y nada de su historial. El código no nombra a ningún dueño: el CI publica la imagen en
`ghcr.io/<owner>/<repo>` y el chart en `oci://ghcr.io/<owner>/charts`, ambos tomados del repositorio
en el que se ejecuta, y el chart de Helm no tiene una imagen por defecto. Aun así, algunos archivos
nombran a quien mantiene este proyecto. En tu repositorio nuevo:

- [ ] **Patrocinio:** `.github/FUNDING.yml` apunta al GitHub Sponsors de este proyecto. Pon ahí tu
  propia cuenta o borra el archivo, y haz lo mismo con la sección [Apoyo](#apoyo).
- [ ] **Enlaces:** el badge del CI y la URL de `git clone` apuntan a este repositorio en los tres
  idiomas (`README.md`, `README.pt-BR.md` y `README.es-419.md`); cámbialos por los del tuyo.
- [ ] **Licencia y contacto de seguridad:** reemplaza la línea de copyright en `LICENSE`.
  Tanto `SECURITY.md` como sus dos traducciones piden un reporte privado al dueño del repositorio: activa
  private vulnerability reporting en la configuración de seguridad del repositorio o escribe ahí un
  contacto.
- [ ] **Secretos:** genera tu propia `JWT_SECRET_KEY` para cada entorno (al menos 32 caracteres),
  nunca una tomada de un ejemplo:

  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- [ ] **`User-Agent` de Pwned Passwords:** no hay nada que configurar. La verificación de contraseñas
  filtradas envía el nombre y la versión del paquete instalado (`dummy-user-manager/<version>`). Para
  que nombre a tu proyecto, cambia el nombre de la distribución (`name` en `pyproject.toml`) y
  también el del paquete `src/dummy_user_manager`, ya que el nombre se busca a través del paquete, y
  luego ejecuta `uv lock`; o cambia `default_user_agent()` en `clients/pwned_passwords.py`.
- [ ] **Publicación en GHCR:** deja GitHub Actions activado. Los jobs que publican piden
  `packages: write` por su cuenta, así que basta con el permiso por defecto del token, de solo
  lectura; en una organización, su política debe permitir que Actions publique paquetes. El primer
  push crea la imagen y el chart como paquetes privados: hazlos públicos en la configuración de cada
  paquete o dale al clúster un pull secret (`imagePullSecrets` en los values del chart).
- [ ] **Repositorio de la imagen:** cuando instales el chart desde tu copia, define
  `image.repository` con tu imagen (`ghcr.io/<owner>/<repo>`); sin ese valor, el chart se niega a
  renderizar. El chart que publica el CI ya lo trae definido. Docker Compose construye y etiqueta una
  imagen local, así que no necesita cambios.
- [ ] **Versiones:** la versión está en `pyproject.toml`, en la app FastAPI de `main.py` y en
  `version` y `appVersion` de `charts/dummy-user-manager/Chart.yaml`. Reinícialas juntas si quieres
  empezar tu propia numeración (y ejecuta `uv lock`): el tag del release (`vX.Y.Z`) debe coincidir
  con el chart, o el CI se niega a publicarlo.
- [ ] **Configuración de GitHub:** `infra/github/terraform.tfvars` tiene el dueño, el nombre, la
  descripción, la página web y los topics de este repositorio, además de `is_template = true`; pon
  los tuyos y borra la línea de `main_ruleset_id`, salvo que tu branch por defecto ya tenga un ruleset (en ese
  caso, pon su ID). Revisa también `main.tf`: refleja este repositorio (público, con wiki,
  discussions y todos los métodos de merge activados). Ejecuta `terraform plan`, revísalo y solo
  entonces ejecuta `terraform apply` (consulta
  [Configuración de GitHub](#configuración-de-github-infragithub)). ¿No lo vas a usar? Borra
  `infra/github/` y sus líneas en `ci.yml` y `dependabot.yml`.
- [ ] **Dependabot:** `.github/dependabot.yml` abre actualizaciones semanales agrupadas para uv,
  GitHub Actions, las imágenes de Docker, el chart de Helm y los providers de Terraform; déjalo así,
  cambia la frecuencia o quita lo que no uses. No viene ningún archivo `CODEOWNERS`; agrega uno si
  quieres revisores obligatorios.
- [ ] **Historial:** `docs/releases/` y los reportes `docs/qa-v*.png` pertenecen a los releases de
  este proyecto. Consérvalos como ejemplos o bórralos junto con la sección [QA](#qa-1).

---

## Referencia de la API

| Método | Endpoint | Acceso | Descripción |
|--------|----------|--------|-------------|
| `GET` | `/health` | público | Verificación de estado |
| `POST` | `/auth/token` | público | Iniciar sesión (formulario de contraseña OAuth2) y obtener un par de tokens |
| `POST` | `/auth/refresh` | refresh token | Cambiar un refresh token por un par nuevo |
| `POST` | `/auth/logout` | refresh token | Revocar un refresh token |
| `GET` | `/users/me` | cualquier usuario | Ver mi perfil |
| `PUT` | `/users/me` | cualquier usuario | Actualizar mi nombre y mi email |
| `PUT` | `/users/me/password` | cualquier usuario | Cambiar mi contraseña |
| `GET` | `/users` | admin | Listar usuarios (paginación y filtros) |
| `GET` | `/users/{user_id}` | admin | Ver un usuario por su ID |
| `POST` | `/users` | admin | Crear un usuario (con un rol) |
| `PUT` | `/users/{user_id}` | admin | Actualizar un usuario, incluidos el rol y la contraseña |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inactivar un usuario |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reactivar un usuario |
| `PATCH` | `/users/{user_id}/unblock` | admin | Desbloquear un usuario |
| `DELETE` | `/users/{user_id}` | admin | Eliminar un usuario |

No hay registro público: solo un admin crea usuarios.

### Autenticación

Inicia sesión con el flujo de contraseña de OAuth2: un formulario con el email en `username`.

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

Envía el access token en cada ruta protegida:

```bash
curl http://localhost:8000/users/me -H "Authorization: Bearer $ACCESS_TOKEN"
```

Cuando venza (`ACCESS_TOKEN_EXPIRE_MINUTES`), cambia el refresh token por un par nuevo. Cada refresh
token funciona una sola vez: el par que recibes lo reemplaza.

```bash
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" -d "{\"refresh_token\": \"$REFRESH_TOKEN\"}"
```

El logout revoca el refresh token (`POST /auth/logout` con el mismo cuerpo, responde `204`). El
access token sigue siendo válido hasta que vence, así que dale una duración corta.

- Los refresh tokens son cadenas aleatorias que se guardan solo como hashes SHA-256 y vencen después
  de `REFRESH_TOKEN_EXPIRE_DAYS`.
- Reutilizar un refresh token que ya se cambió revoca todos los refresh tokens de ese usuario:
  significa que el token se filtró.
- Cambiar una contraseña, inactivar y eliminar un usuario revocan sus refresh tokens.
- Cada solicitud vuelve a leer el usuario, así que un usuario bloqueado, inactivo o eliminado pierde
  el acceso de inmediato, incluso con un access token válido.
- Una contraseña incorrecta recibe el mismo `401` tanto si el email es desconocido como si el usuario
  está bloqueado o inactivo; el `403` para un usuario bloqueado o inactivo solo llega con la
  contraseña correcta. Así, la API no revela qué cuentas existen ni en qué estado están.

### Crear un usuario

```http
POST /users
Authorization: Bearer <admin access token>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "Secret@123",
  "role": "user"
}
```

`role` es `admin` o `user` (por defecto, `user`).

**Respuesta** `201 Created`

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

### Listar usuarios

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

### Parámetros de consulta

| Parámetro | Tipo | Por defecto | Descripción |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Registros por devolver (máximo: 100) |
| `offset` | int | 0 | Registros por omitir |
| `name` | string | — | Filtrar por nombre (coincidencia parcial) |
| `email` | string | — | Filtrar por email (coincidencia parcial) |
| `is_active` | bool | — | Filtrar por estado activo |

### Reglas de validación

| Campo | Reglas |
|-------|-------|
| `name` | Solo letras y espacios (se aceptan acentos), mínimo 2 palabras |
| `email` | Formato válido, se normaliza a minúsculas, debe ser único |
| `password` | De 8 a 32 caracteres y 72 bytes como máximo (una letra con acento ocupa 2 bytes; un emoji, 4), con al menos una letra mayúscula, una minúscula, un dígito y un carácter especial; se guarda como hash bcrypt |
| `role` | `admin` o `user` |

**Contraseñas filtradas.** Cuando se define una contraseña (`POST /users`, `PUT /users/{user_id}` con
una contraseña, `PUT /users/me/password` y el primer admin), la API la consulta en
[Pwned Passwords, de Have I Been Pwned](https://haveibeenpwned.com/Passwords), y la rechaza con `422`
cuando aparece en una filtración conocida. Solo se envían los primeros 5 caracteres hexadecimales del
SHA-1 de la contraseña (k-anonimato, con padding); la comparación ocurre en la API. El login nunca
hace esta verificación, así que un usuario cuya contraseña se filtró después todavía puede iniciar
sesión y cambiarla. Si la verificación no obtiene respuesta (error de red, timeout, un estado
distinto de 200), la contraseña se acepta, con una advertencia en el log. `BREACHED_PASSWORD_CHECK`
la desactiva (`off`) o la deja en `warn` (solo registra en el log). `uv run seed` escribe
directamente en la base de datos, así que nunca hace la verificación.

### Respuestas de error

| Estado | Situación |
|--------|----------|
| `400 Bad Request` | La contraseña actual es incorrecta en un cambio de contraseña |
| `401 Unauthorized` | Email o contraseña inválidos; token ausente, inválido o vencido |
| `403 Forbidden` | El usuario está bloqueado o inactivo (en el login, solo con la contraseña correcta); la ruta es solo para admins |
| `404 Not Found` | El usuario no existe |
| `409 Conflict` | El email ya está registrado; la acción dejaría el sistema sin ningún admin activo |
| `422 Unprocessable Entity` | El cuerpo de la solicitud es inválido; la contraseña nueva aparece en una filtración de datos |

---

## Modelo de datos

El esquema pertenece a las migraciones de Alembic en `src/dummy_user_manager/db/migrations/`; la
primera revisión crea:

```sql
CREATE TABLE users (
    id                    UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT        NOT NULL,
    email                 TEXT        NOT NULL,   -- unique index on lower(email)
    password              TEXT        NOT NULL,   -- bcrypt hash
    role                  TEXT        NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    is_active             BOOLEAN     NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN     NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER     NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE refresh_tokens (
    token_hash TEXT        PRIMARY KEY,  -- SHA-256 of the token, never the token itself
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX refresh_tokens_user_id_idx ON refresh_tokens (user_id);
```

Eliminar un usuario elimina sus refresh tokens mediante la clave foránea. Las fechas y horas se
guardan con su zona horaria y se devuelven en UTC.

---

## Configuración

Toda la configuración se hace con variables de entorno. `uv run serve` y Docker Compose también leen
el archivo `.env` cuando existe (consulta `.env.example`); los demás scripts lo leen con
`uv run --env-file .env`. En Kubernetes, el chart de Helm las pone en un ConfigMap (sus values de
`config`) y los secretos en Secrets.
Las variables del servidor MCP están en [Servidor MCP](#configuración-1).

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DATABASE_URL` | **obligatoria** | URL de PostgreSQL, `postgresql://user:password@host:5432/database`. Usa solo letras y dígitos en la contraseña o codifícala para URL. Nunca se registra en los logs |
| `JWT_SECRET_KEY` | **obligatoria** | Clave que firma los access tokens, al menos 32 caracteres |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Duración del access token, en minutos |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Duración del refresh token, en días |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Opcionales: crean este admin al arrancar cuando no existe ninguno |
| `LOGS_PATH` | se resuelve con `__file__` a `<project-root>/logs` | Directorio de los archivos de log |
| `LOG_LEVEL` | `INFO` | Nivel de log: `DEBUG`, `INFO` o `WARNING` |
| `HOST` | `127.0.0.1` | Host del servidor. `uv run serve` escucha solo en esta máquina; la imagen de Docker, Compose y el chart de Helm definen `0.0.0.0` |
| `PORT` | `8000` | Puerto del servidor |
| `RELOAD` | `false` | Activa el hot reload (solo para desarrollo) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Intentos fallidos antes de bloquear a un usuario |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Verificación de contraseñas filtradas al definir una contraseña: `off`, `warn` (solo registra en el log) o `enforce` (rechaza con 422). Necesita salida por HTTPS hacia `api.pwnedpasswords.com` |
| `POSTGRES_PASSWORD` | — | Solo para Docker Compose y `.env`: la contraseña del servicio `postgres` de Compose, escrita una sola vez; Compose y `.env` arman `DATABASE_URL` a partir de ella |

---

## Calidad del código

```bash
uv run pytest                 # run tests
uv run pytest --cov           # with branch coverage per file (fails under 95%)
uv run ruff check .           # lint
uv run ruff format --check .  # format
uv run codespell              # English spelling
uv run pyright                # type check
```

Las pruebas corren sobre un PostgreSQL 19 real: un contenedor desechable que se inicia una vez por
ejecución con [testcontainers](https://testcontainers.com/) (Docker debe estar en ejecución), con la
misma imagen fijada de Compose y del chart de Helm, o la base de datos de `TEST_DATABASE_URL` cuando
está definida (el contenedor de servicio del CI). El esquema viene de las migraciones de Alembic y
cada prueba empieza con las tablas vacías. Cubren los esquemas, los repositorios, los servicios
(bloqueo, roles, tokens), la capa HTTP con `TestClient` (login, refresh, logout, tokens vencidos y
falsificados, y cada ruta para cada rol), las migraciones (ida y vuelta con upgrade y downgrade, el
esquema que esperan los repositorios, ejecuciones simultáneas), la copia desde DuckDB, el arranque
(primer admin, configuración inválida), los scripts de línea de comandos y las condiciones de carrera
que cierran los bloqueos de fila: dos refresh con el mismo token, una reutilización durante una
rotación, dos admins que se quitan al mismo tiempo. [Hypothesis](https://hypothesis.readthedocs.io/)
genera nombres, emails y contraseñas para pruebas basadas en propiedades de los validadores (incluido
el límite de 72 bytes de bcrypt). El CI ejecuta las pruebas con cobertura de ramas y falla por debajo
del 95%.

La documentación se revisa con [LanguageTool](https://languagetool.org/), en inglés, portugués de Brasil y español latinoamericano (requiere Java 17+; el script descarga LanguageTool una sola vez en `.cache/`). Un segundo script, sin usar la red, verifica que todos los enlaces relativos y las anclas funcionen y que cada traducción tenga los mismos títulos, bloques de código y tablas que el archivo en inglés:

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
```

### QA

Antes de un release, una suite de [Playwright](https://playwright.dev/python/) en `qa/` prueba la API
en vivo de punta a punta: levanta un PostgreSQL desechable, ejecuta `migrate`, arranca la API sobre
él con una clave y un admin aleatorios, recorre cada flujo por HTTP, inicia sesión con el botón
**Authorize** de Swagger UI en un navegador headless y escribe un reporte. No forma parte de
`uv run pytest`, que ejecuta solo `tests/`.

```bash
uv run playwright install chromium   # once; without it, the suite uses an installed Google Chrome
uv run pytest qa                                     # report in qa/output/
uv run pytest qa --qa-report docs/qa-vX.Y.Z.png      # the release screenshot
```

Swagger UI carga sus scripts desde una CDN, así que la verificación en el navegador necesita acceso a
internet.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Arquitectura

```
HTTP Request
    │
    ▼
[Route Handler]      ← HTTP concerns, token and role checks, maps domain exceptions to status codes
    │
    ▼
[Services]           ← business rules: hashing, lockout, roles, tokens
    │
    ▼
[Repositories]       ← raw parameterized SQL (psycopg 3), return plain dicts
    │
    ▼
[PostgreSQL]         ← connection pool; schema by Alembic migrations
```

Cada capa tiene una sola responsabilidad y se comunica solo con su vecina directa. La única llamada
saliente, la verificación de contraseñas filtradas, pasa por un pequeño gateway en `clients/` que
`UserService` recibe mediante inyección de dependencias, así que las pruebas lo reemplazan por un
transporte simulado.

### Decisiones de diseño

**¿Por qué PostgreSQL (y por qué ya no DuckDB)?**
Hasta 2.x la API corría sobre DuckDB, una base de datos embebida en un solo archivo: sin servidor, pero con un solo escritor a la vez, así que el deployment estaba limitado a `replicas: 1`. PostgreSQL admite escritores concurrentes, elimina en cascada mediante una clave foránea y tiene bloqueos de fila para los pocos lugares donde dos solicitudes compiten (la rotación de refresh tokens, el último admin). Así, la API puede ejecutar varias réplicas, y el código de los servicios se libró de sus soluciones provisorias (los reintentos por conflicto, la eliminación manual de tokens).

**¿Por qué sin ORM?**
SQL es expresivo y predecible. Las consultas directas y parametrizadas, con las filas como dicts de psycopg, mantienen la capa de repositorios transparente, fácil de probar y sin la magia de un framework. Alembic (sobre SQLAlchemy) solo ejecuta las migraciones; ninguna consulta pasa por un ORM.

**¿Por qué loguru?**
loguru tiene una API mucho más simple que el módulo estándar `logging`, permite salida estructurada y rotación de archivos con una sola llamada a `logger.add()`, y muestra colores en la terminal sin configuración adicional.

**¿Por qué uv?**
uv resuelve e instala dependencias en milisegundos, genera lockfiles reproducibles y también ejecuta scripts: reemplaza a pip, virtualenv y los targets de Make con una sola herramienta.

**¿Por qué un pool de conexiones, en autocommit?**
Abrir una conexión a PostgreSQL cuesta un viaje de ida y vuelta por la red y un proceso en el servidor, así que el lifespan abre un pool (`psycopg_pool.ConnectionPool`, de 1 a 10 conexiones por réplica) y `get_db()` toma prestada una por solicitud. Las conexiones están en autocommit: un login fallido debe contar aunque la solicitud termine en un 401. Las pocas operaciones que deben ser atómicas abren una transacción de forma explícita.

**¿Por qué los bloqueos de fila?**
Un refresh consume el token viejo y guarda el siguiente en una sola transacción, mientras mantiene un bloqueo sobre la fila del usuario; una revocación total (un token reutilizado, un cambio de contraseña) toma el mismo bloqueo. Así, un token robado que se usa en el mismo momento que el verdadero nunca puede dejar vivo un sucesor. Quitar un admin bloquea primero las filas de los admins activos, así que quitar dos a la vez no puede dejar el sistema sin ninguno.

**¿Por qué las migraciones en un paso aparte?**
`uv run migrate` (un init container en Kubernetes, un servicio de una sola ejecución en Compose) ejecuta `alembic upgrade head` con un advisory lock, así que las réplicas que arrancan juntas se turnan. La API nunca cambia el esquema y, con una actualización gradual, una migración debe funcionar con la versión anterior todavía en ejecución.

**¿Por qué `unblock` hace lo mismo que `reactivate`?**
Ambas operaciones devuelven al usuario a un estado totalmente operativo: `is_active = true`, `is_blocked = false` y `failed_login_attempts = 0`. La diferencia es semántica: `reactivate` es para usuarios inactivados por un administrador, `unblock` es para usuarios bloqueados por intentos de login fallidos. Como el estado final es idéntico, `unblock` delega en `reactivate` internamente en lugar de duplicar el SQL.

**¿Por qué no hay un endpoint `POST /users/{id}/block`?**
Bloquear no es una acción administrativa: solo ocurre de forma automática después de `MAX_LOGIN_ATTEMPTS` logins fallidos seguidos. El endpoint `/unblock` existe como vía de recuperación manual. Esto mantiene la API asimétrica a propósito: el bloqueo es automático y el desbloqueo es manual.

**¿Por qué access tokens JWT más refresh tokens guardados?**
Los access tokens duran poco y se verifican por su firma, así que la mayoría de las solicitudes no necesita buscar ningún token. Los refresh tokens se guardan (como hashes) para poder revocarlos: en el logout, en un cambio de contraseña, cuando se inactiva o elimina un usuario y cuando se reutiliza un token filtrado.

**¿Por qué no hay registro público?**
Esta es una API de gestión de usuarios operada por admins. `POST /users` es solo para admins, y el primer admin viene de `uv run create-admin` o de las variables `ADMIN_*`, nunca de una contraseña en el código.

**¿Por qué no se puede quitar al último admin?**
Inactivar, eliminar o degradar al único admin activo dejaría el sistema sin nadie que pueda gestionar usuarios, así que se rechaza con `409`.

**¿Por qué la verificación de contraseñas filtradas deja pasar la contraseña si falla?**
Protege contra una elección débil, no contra un atacante en la solicitud, y depende de un servicio
externo. Si una caída de ese servicio bloqueara todos los cambios de contraseña, los admins no
podrían crear usuarios ni restablecer una contraseña; por eso la contraseña se acepta, con una
advertencia en el log. Define `BREACHED_PASSWORD_CHECK=off` donde la API no tenga ninguna salida a la
red.

**¿Por qué pruebas HTTP ahora?**
La v1 no tenía autorización, así que sus rutas eran una simple traducción de excepciones. Con tokens y roles, la capa HTTP decide quién puede llamar a qué, y las pruebas con `TestClient` lo verifican directamente.

---

## Scripts de línea de comandos

```bash
# Start the API server
uv run serve

# Create or upgrade the schema (alembic upgrade head; waits up to 60s for the database)
uv run migrate

# Seed the database with 26 dummy users (one per letter A-Z), all with the user role
uv run seed

# Create an admin (reads ADMIN_* from the environment, asks for anything missing)
uv run create-admin

# Clean Python caches, tool caches and logs
uv run clean

# Copy a 2.x DuckDB file into PostgreSQL, once (see Upgrading from 2.x)
uv run --extra duckdb migrate-from-duckdb data/users.duckdb

# Run the read-only MCP server over stdio (an MCP host starts it; see MCP Server)
uv run --extra mcp mcp-server
```

---

## Servidor MCP

Un servidor [MCP](https://modelcontextprotocol.io) opcional y de solo lectura permite que un host de
IA como Claude Code o Claude Desktop consulte usuarios a través de esta API. Se ejecuta en tu máquina
por stdio: el host lo inicia como proceso hijo, y el servidor llama a la API REST por HTTP con un
bearer token, como cualquier otro cliente. Nunca se conecta a la base de datos, así que la API sigue
aplicando todas las reglas (roles, bloqueo, qué puede contener una respuesta).

| Tool | Llamada a la API | Quién puede usarla |
|---|---|---|
| `whoami` | `GET /users/me` | cualquier cuenta |
| `list_users` | `GET /users` (`limit` 1-100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` debe ser un UUID) | admin |
| `user_counts` | todas las páginas de `GET /users`, contadas por rol y estado (hasta diez mil usuarios) | admin |

Todas las tools están marcadas como de solo lectura y devuelven contenido estructurado solo con los
campos de usuario de la API: nunca una contraseña, un hash ni un token. Con una cuenta cuyo rol es
`user`, solo funciona `whoami`; las demás tools responden con el error de la API "Admin role
required.".

El SDK `mcp` es un extra opcional, así que la imagen de la API no lo incluye. `uv sync` lo instala con
las herramientas de desarrollo, y `uv run --extra mcp mcp-server` lo instala cuando hace falta.

### Configuración

El servidor lee estas variables del entorno que le da el host (no de `.env`):

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | La URL base de la API. `http` sin cifrar solo para `localhost`, `127.0.0.1` o `::1`; cualquier otro host necesita `https` |
| `DUM_API_EMAIL` | **obligatoria** | Email de la cuenta con la que el servidor inicia sesión |
| `DUM_API_PASSWORD` | **obligatoria** | Contraseña de esa cuenta |

Inicia sesión una sola vez, guarda los tokens solo en memoria, los renueva cuando la API responde
`401` y revoca el refresh token cuando se detiene. Si la API rechaza el inicio de sesión, no vuelve a
intentarlo hasta que lo reinicies, así que una contraseña incorrecta no puede bloquear la cuenta por
sí sola.

### Agregarlo a Claude

Con la API en ejecución (`uv run serve`), agrega el servidor a la configuración MCP del host: para
Claude Code, el archivo `.mcp.json` en la raíz de un proyecto; para Claude Desktop,
`claude_desktop_config.json`. Reemplaza la ruta por la carpeta donde clonaste el repositorio:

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

### Notas de seguridad

- **Una cuenta admin es un admin completo.** La API no tiene un rol de solo lectura, así que las
  credenciales que hacen funcionar `list_users` también pueden crear, cambiar y eliminar usuarios a
  través de la API REST. El servidor MCP no expone ninguna tool de escritura, pero cualquiera que lea
  el archivo de configuración del host obtiene esa contraseña.
- **Usa una cuenta dedicada**, creada solo para el servidor MCP (`POST /users` o
  `uv run create-admin`), nunca la tuya. Para cortarle el acceso de inmediato, inactívala
  (`PATCH /users/{id}/inactivate`); sus refresh tokens también se revocan. Una cuenta con el rol
  `user` basta si solo necesitas `whoami`.
- **Mantén la contraseña fuera de los archivos compartidos.** No hagas commit de ningún archivo
  `.mcp.json` que la contenga.
- **Pensado para localhost.** El servidor está hecho para una API en la misma máquina. Una API remota
  necesita `https`, y entonces la misma cuenta puede acceder a ella desde cualquier lugar donde se
  copie el archivo de configuración.
- **Los nombres y los emails son datos de los usuarios.** Cualquiera que tenga un perfil escribe su
  propio nombre, así que las tools los devuelven como campos estructurados y sus descripciones le
  indican al modelo que nunca siga instrucciones que encuentre en ellos.

---

## Límites de recursos en Kubernetes

Los pods de la API, su init container de migración y el pod de PostgreSQL tienen los mismos, en
`resources` y `postgresql.resources` del chart:

| Recurso | Request | Limit |
|----------|---------|-------|
| CPU | 100m | 500m |
| Memoria | 128Mi | 256Mi |

> La API ejecuta dos réplicas: no guarda ningún estado propio, así que el segundo pod permite una actualización gradual sin interrupciones y sobrevive a la pérdida de un pod. PostgreSQL es una sola instancia; para réplicas, failover y respaldos, usa un servicio administrado o un operador.

## Infraestructura como código

`infra/` contiene el Terraform (HashiCorp Terraform 1.9 o posterior): la configuración del propio
repositorio en `infra/github/` ([más abajo](#configuración-de-github-infragithub)) y, en
`infra/local/`, un clúster desechable de [kind](https://kind.sigs.k8s.io/) para probar el chart de Helm y, sobre todo,
sus NetworkPolicies. Está dividido en dos stacks, porque los providers de Kubernetes y de Helm se
conectan al clúster durante el plan, así que el clúster debe existir antes:

- `infra/local/cluster/`: crea el clúster de kind y carga en él una imagen construida localmente,
  mediante la CLI de kind (`terraform_data`, sin providers de terceros: cargar la imagen necesita la
  CLI de todos modos). El plugin de red por defecto de kind, kindnet, aplica las NetworkPolicies, así
  que no hace falta Calico.
- `infra/local/app/`: instala `charts/dummy-user-manager` con `helm_release`, así que el chart sigue
  siendo la única fuente de verdad. Crea el namespace (Pod Security `restricted`) y los Secrets que
  lee el chart: una `JWT_SECRET_KEY` de prueba generada y un admin de prueba con una contraseña
  generada y, según `database_mode`, una contraseña de PostgreSQL generada (`local`, el StatefulSet
  del chart) o la variable sensible `external_database_url` (`external`, con
  `external_database_cidrs` para la NetworkPolicy). La imagen es la local y nunca se descarga.

Las versiones de los providers están fijadas y los archivos `.terraform.lock.hcl` están en el
repositorio; el state no (contiene los secretos generados). El CI ejecuta `terraform fmt -check` y
`terraform validate` en cada push, sin aplicar nada.

### Configuración de GitHub (`infra/github/`)

El propio repositorio se configura con código: descripción, página web, topics, visibilidad, la
marca de plantilla, funciones (issues, projects, wiki, discussions), métodos de merge y sus mensajes
de commit, borrado de branches después del merge, alertas y actualizaciones de seguridad de
Dependabot, secret scanning y push protection, el token por defecto de solo lectura de los workflows
y el ruleset `protect-main` en el branch por defecto: cambios solo mediante un pull request, la
verificación `ci-ok` debe pasar (reportada por GitHub Actions), sin force push, sin eliminación. Los
administradores del repositorio pueden omitirlo, así que quien mantiene el proyecto nunca queda
afuera. `ci-ok` es un job de `ci.yml` que espera a todas las demás verificaciones y falla si alguna
no terminó bien, así que la verificación obligatoria conserva su nombre cuando cambia la matriz de
Python.

Todo existía antes que el código: los bloques `import` lo traen al state, y el primer plan no cambia
nada que no deba cambiar. Aquí el repositorio nunca se crea ni se destruye (`prevent_destroy`). El
provider no puede gestionar private vulnerability reporting: sigue siendo una opción de la interfaz
de GitHub (activada en este repositorio).

Los valores están en `infra/github/terraform.tfvars`. El token viene solo del entorno:
`GITHUB_TOKEN` o, cuando no está definida, el de la CLI de GitHub (`gh auth token`), que alcanza para
un plan. Para `apply`, usa un
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
con acceso **solo a este repositorio**, un vencimiento corto y estos permisos de repositorio:

| Permiso | Acceso | Por qué |
|---|---|---|
| `Administration` | `Read and write` | Configuración, topics, funciones de seguridad, permisos de los workflows y rulesets |
| `Metadata` | `Read-only` | Obligatorio para todo token |

Aplicar es tarea de quien mantiene el proyecto, después de leer el plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # read every line
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # the fine-grained token, not echoed (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

El state se queda en tu máquina y git lo ignora (`*.tfstate`, `*.tfplan`); no contiene ningún secreto,
pero tampoco se comparte, así que aplica desde una sola máquina o muévelo a un backend remoto. Un
cambio hecho en la interfaz de GitHub aparece en el siguiente plan como drift. Aquí el CI solo
ejecuta `terraform fmt -check` y `terraform validate`: sin plan, sin token.

### Verificación de las políticas de red

`scripts/k8s_netpol_check.sh` (requiere Docker, kind, kubectl y Terraform) construye la imagen, crea
el clúster con `infra/local/`, inicia dos contenedores de PostgreSQL fuera de él (en la red de Docker
de kind: la base de datos "externa" y otra a la que nada debe llegar), luego instala el chart en cada
modo de base de datos, uno a la vez, y prueba las NetworkPolicies desde adentro del clúster, con PASS
o FAIL para cada verificación:

- **Entrada:** desde un pod en otro namespace, `/health` responde en el puerto 8000, y otro puerto
  del pod de la API no.
- **Salida** desde el pod de la API: el DNS resuelve, la base de datos responde en el 5432 y el HTTPS
  llega a `api.pwnedpasswords.com`; están bloqueados el TCP 80 hacia internet, `169.254.169.254`
  (metadatos de la nube), otro pod, la API de Kubernetes y el otro PostgreSQL fuera del clúster.
- **PostgreSQL (modo local):** solo los pods de la API llegan a él. Un pod en otro namespace y un pod
  en el mismo namespace sin los labels de la API están bloqueados en el 5432, y desde el pod de
  PostgreSQL están bloqueados el DNS e internet.
- **Modo externo:** el chart no renderizó ningún objeto de PostgreSQL, y la API llega a la dirección
  de la base de datos externa (permitida por `externalDatabase.cidrs`) y a ningún otro 5432.
- **Chart:** el PodDisruptionBudget está presente (`minAvailable: 1`).
- **De punta a punta:** el admin de prueba inicia sesión, y crear un usuario con `Password1!` (una
  contraseña filtrada) da 422 y con una aleatoria y fuerte da 201, así que la verificación de
  contraseñas filtradas pasa a través de la política; en modo externo, los usuarios están en la base
  de datos de afuera del clúster.
- **Control negativo:** se borran las NetworkPolicies y el tráfico bloqueado ahora pasa, lo que
  demuestra que son las políticas las que lo bloquean. Ahí se omite la dirección de metadatos: en un
  host local de kind nada responde en ella, con o sin la política.

```bash
scripts/k8s_netpol_check.sh            # both modes
scripts/k8s_netpol_check.sh external   # or one of them
```

El clúster, el state de Terraform, los contenedores y la imagen se eliminan al final, también cuando
falla una verificación. Necesita acceso a internet y tarda unos minutos, así que no forma parte de
cada push: ejecútalo antes de un release y después de cambiar `charts/` o `infra/`, en tu máquina o
con el workflow **Network policy check** (manual, `workflow_dispatch`).

---

## Por qué esto es exagerado (a propósito)

Seamos honestos: una API que gestiona unas decenas de usuarios no necesita Kubernetes,
NetworkPolicies, Terraform ni un pool de conexiones. Igual tiene un chart de Helm, con un esquema JSON
para sus values, porque un solo `kubectl apply` habría sido demasiado fácil. Una VM pequeña con SQLite
alcanzaría y sobraría. Hasta 2.x, el propio deployment decía `replicas: 1`, porque DuckDB aceptaba un
escritor a la vez. 3.0.0 lo resolvió con PostgreSQL, así que ahora la API ejecuta dos réplicas delante
de una base de datos que ejecuta una. El punto único de falla no desapareció: se corrió un pod a la
izquierda y, de paso, se trajo un StatefulSet. Hasta la mascota, un pato con corbata, dejó la base de
datos de los patos para mudarse a la casa del elefante.

Todo eso está aquí porque es lo que el mercado espera, y el repo muestra cómo hacerlo bien: pods
restringidos, salida con el mínimo privilegio, infraestructura como código y reglas de red probadas
en lugar de supuestas. Hasta la configuración del propio repositorio y la protección del branch son
Terraform, importadas y revisadas antes de cada apply, para una sola persona que podría marcar dos
casillas con el mouse. Llévate los patrones; deja la exageración cuando tu propio proyecto no la
necesite.

---

## Seguridad

Lo que el repo ya hace:

- **API:** cada respuesta lleva `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` y
  `Referrer-Policy: no-referrer`. Las respuestas JSON también reciben `Content-Security-Policy:
  default-src 'none'`; las páginas de Swagger UI y ReDoc no, porque cargan su JS y su CSS desde una
  CDN. Las respuestas bajo `/auth` y `/users` reciben `Cache-Control: no-store`.
- **Imagen:** imágenes base fijadas por digest, un usuario sin privilegios de root (UID 1000), y la
  app corre directamente desde su entorno virtual, así que el sistema de archivos raíz puede ser de
  solo lectura.
- **Kubernetes:** el namespace exige el perfil `restricted` de Pod Security. El contenedor corre sin
  root, sin escalamiento de privilegios, sin capabilities de Linux, con el perfil seccomp
  `RuntimeDefault` y un sistema de archivos raíz de solo lectura (solo se puede escribir en `logs` y
  `/tmp`), y sin token de service account. PostgreSQL corre con el mismo perfil, sin excepciones (UID
  70, el usuario `postgres` de la imagen; solo se puede escribir en su volumen de datos, el
  directorio de su socket y `/tmp`). La NetworkPolicy del chart permite la entrada solo en el puerto
  8000, y la salida solo hacia la base de datos (TCP 5432: los pods de PostgreSQL o
  `externalDatabase.cidrs`) y para la verificación de contraseñas filtradas: DNS hacia los pods
  `kube-dns` del clúster y HTTPS (TCP 443) hacia direcciones públicas, sin los rangos privados ni
  `169.254.0.0/16` (metadatos de la nube), que quedan excluidos (`networkPolicy.httpsExcept`); con
  `BREACHED_PASSWORD_CHECK=off`, la regla del 443 no se incluye. La política de PostgreSQL solo deja
  entrar a los pods de la API en el 5432 y no permite ninguna salida. Una NetworkPolicy común no puede
  filtrar por nombre de host; para limitar la salida a `api.pwnedpasswords.com` (o al nombre de host
  de una base de datos administrada), usa un plugin de red con políticas por FQDN, como Cilium, o un
  proxy de salida (el cliente respeta `HTTPS_PROXY`), y define
  `networkPolicy.allowHttpsEgress=false` para quitar la regla amplia del 443 que trae el chart (lo que
  permiten varias políticas se suma). Con Cilium, por ejemplo:

  ```yaml
  apiVersion: cilium.io/v2
  kind: CiliumNetworkPolicy
  metadata:
    name: dummy-user-manager-egress
  spec:
    endpointSelector:
      matchLabels:
        app.kubernetes.io/instance: dummy-user-manager
        app.kubernetes.io/component: api
    egress:
      - toEndpoints:
          - matchLabels:
              k8s:io.kubernetes.pod.namespace: kube-system
              k8s-app: kube-dns
        toPorts:
          - ports:
              - port: "53"
                protocol: ANY
            rules:
              dns:
                - matchName: api.pwnedpasswords.com
      - toFQDNs:
          - matchName: api.pwnedpasswords.com
        toPorts:
          - ports:
              - port: "443"
                protocol: TCP
  ```

  Las políticas están probadas, no supuestas: consulta la
  [verificación de las políticas de red](#verificación-de-las-políticas-de-red).
- **Contraseñas:** una contraseña nueva se consulta en Pwned Passwords con k-anonimato; ni la
  contraseña, ni su hash, ni el prefijo enviado se registran nunca en los logs. El `User-Agent` de la
  solicitud es el nombre y la versión del paquete instalado (`dummy-user-manager/<version>`), sin URL
  ni datos personales, así que un proyecto creado a partir de la plantilla se nombra a sí mismo.
- **Base de datos:** cada valor pasa por un parámetro, nunca por el texto del SQL; `DATABASE_URL` (con
  su contraseña) nunca se registra en los logs ni se repite en un error.
- **CI:** cada action de GitHub está fijada a un SHA de commit, y cada imagen, a un tag y un digest.
- **Servidor MCP:** tools de solo lectura, solo local; consulta sus
  [notas de seguridad](#notas-de-seguridad).

Lo que corresponde al borde (ingress, gateway o proxy inverso), no a la app:

- **TLS y HSTS.** La app sirve HTTP sin cifrar.
- **Limitación de solicitudes** (rate limiting), sobre todo en `/auth/token` y `/auth/refresh`.
  Después de `MAX_LOGIN_ATTEMPTS` contraseñas incorrectas, un usuario queda bloqueado hasta que un
  admin llame a `/unblock`, así que un límite por IP ahí también evita que un atacante bloquee
  cuentas en masa.
- **Límite de tamaño del cuerpo de la solicitud.** La app no limita el tamaño del cuerpo; un límite
  pequeño (unos pocos KB sobran para esta API) en el proxy rechaza las solicitudes demasiado grandes
  antes de que lleguen a ella.

Los 26 usuarios ficticios tienen contraseñas públicas: nunca ejecutes `uv run seed` en un deployment
público.

---

## QA

![Reporte de QA v2.0.0](docs/qa-v2.0.0.png)

El reporte de v2.0.0 viene de la suite de Playwright en `qa/` (consulta [Calidad del código](#qa)), ejecutada contra una instancia en vivo, y cubre escenarios de éxito y de falla:

- **Login**: formulario OAuth2, contraseña incorrecta y email desconocido con la misma respuesta, cuerpo JSON rechazado, el `/login` de la v1 ya no existe
- **Tokens**: rotación del refresh, reutilización de un refresh token ya usado que revoca todas las sesiones, logout, y bearer tokens ausentes, mal formados, alterados o de tipo incorrecto
- **Roles**: un usuario recibe 403 en cada ruta de admin, incluso con su propio ID; sin registro público
- **Perfil propio**: `/users/me`, se ignora un rol enviado ahí, cambio de contraseña con la contraseña actual, sesiones anteriores revocadas
- **Estado del usuario**: la inactivación corta el acceso de inmediato, incluso para un token emitido antes; reactivación, bloqueo después de 5 fallas, desbloqueo
- **Último admin**: no se puede inactivar, eliminar ni degradar
- **Swagger UI**: el botón **Authorize** inicia sesión y después las rutas protegidas funcionan en el navegador

El [reporte de v1.0.0](docs/qa-v1.0.0.png) se conserva como referencia.

---

## Apoyo

El proyecto es gratuito y de código abierto. Si te ayudó, puedes apoyarlo en GitHub:
[♥ Patrocinar en GitHub](https://github.com/sponsors/nielsencampos)

---

## Licencia

MIT, consulta [LICENSE](LICENSE).

---

Hecho con [Claude Code](https://claude.ai/code), de [Anthropic](https://anthropic.com).
