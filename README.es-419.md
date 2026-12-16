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
[![Servidor MCP](https://img.shields.io/badge/MCP-server-555555)](#servidor-mcp)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## ¿Qué es esto?

Dummy User Manager es una API de gestión de usuarios con cuatro tablas y veintiún endpoints, envuelta
en todo lo que se espera de un servicio en producción: access tokens JWT, refresh tokens rotativos y
tokens personales, roles de admin y de usuario, un bloqueo de login que no revela qué cuentas existen, una verificación
de contraseñas filtradas, PostgreSQL con migraciones de Alembic, un chart de Helm con hardening,
Terraform para un clúster local, NetworkPolicies probadas en lugar de supuestas y un servidor
MCP. Es mucho más de lo que necesitan unas decenas de usuarios: es
[exagerado a propósito](#por-qué-esto-es-exagerado-a-propósito).

El código en sí sigue siendo pequeño y fácil de leer. Las rutas llaman a los servicios, los servicios
llaman a los repositorios y los repositorios ejecutan SQL parametrizado en PostgreSQL. Sin ORM, sin
abstracciones ocultas.

Una segunda versión de la API, en Go y con el mismo comportamiento, está en [`go/`](go). Quien instala elige una, con
[Docker](#cómo-elegir) o en [Kubernetes](#las-opciones-en-kubernetes).

También es una plantilla de GitHub: [Usar esta plantilla](#usar-esta-plantilla) enumera lo que hay
que cambiar en un repositorio creado a partir de ella.

> Elegí un dominio simple a propósito, para que las decisiones de ingeniería sean más fáciles de examinar. El objetivo del proyecto no es la complejidad del negocio, sino mostrar una implementación limpia, un diseño moderno de API en Python, contenedores, pruebas y un proyecto listo para el deploy.

### Contenido

- [Características](#características) · [Tecnologías](#tecnologías) · [Estructura del proyecto](#estructura-del-proyecto)
- [Primeros pasos](#primeros-pasos): en tu máquina, con Docker, pasar a la otra base de datos, en Kubernetes, actualizar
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
- **Tokens personales**: al estilo de GitHub, para programas: se muestran una sola vez, tienen un alcance (`read` o `read:write`) y un vencimiento, y no sirven para crear otros tokens ni para definir una contraseña
- **Invitaciones**: crea un usuario sin contraseña y deja que la defina con una invitación de un solo uso, que solo puede ver un admin con login
- **Roles**: `admin` gestiona a todos los usuarios; `user` solo consulta y edita su propio perfil y cambia su propia contraseña; el último admin que puede iniciar sesión no se puede quitar ni bloquear
- **Bloqueo por intentos**: cuenta los intentos fallidos y bloquea al usuario después de N fallas seguidas, con el mismo `401` para un email desconocido, así que no se puede averiguar qué cuentas existen
- **Verificación de contraseñas filtradas**: cada contraseña nueva se consulta en Pwned Passwords, de Have I Been Pwned, con k-anonimato (solo salen 5 caracteres de su SHA-1) y se rechaza cuando aparece en una filtración
- **Reactivación y desbloqueo**: endpoints dedicados para recuperar usuarios inactivados por un administrador o bloqueados en el login
- **Paginación y filtros**: listado de usuarios con limit/offset y filtros opcionales por nombre, email y estado
- **Validación de entradas y manejo de errores**: 400, 401, 403, 404, 409 y 422, todos cubiertos
- **Encabezados de seguridad**: `nosniff`, `X-Frame-Options`, `Referrer-Policy`, una CSP estricta en las respuestas JSON y `no-store` en `/auth` y `/users`
- **Logs estructurados**: loguru con rotación de archivos por fecha y hora y nivel configurable por variable de entorno
- **Swagger UI**: documentación interactiva de la API en `/docs`, sin configuración adicional
- **Docker, a tu manera**: Compose levanta la API en Python o en Go, con PostgreSQL o MySQL, en un contenedor o ya en ejecución en otro lugar, con un solo comando; tres imágenes, ninguna corre como root, con las imágenes base fijadas por digest; y un script que pasa todo a la otra base de datos
- **PostgreSQL con migraciones**: un pool de conexiones, SQL directo y parametrizado, una clave foránea con cascada, bloqueos de fila donde dos solicitudes compiten, y migraciones de Alembic (`uv run migrate`)
- **Chart de Helm**: cualquiera de las dos API con cualquiera de las dos bases de datos, en el clúster o fuera de él (URL y CA desde Secrets, certificado verificado), con el servidor MCP si lo quieres; dos réplicas con Pod Security `restricted` que migran en un init container, un PodDisruptionBudget y NetworkPolicies, en IPv4 e IPv6; se publica en GHCR como chart OCI en cada release
- **Terraform y una red probada**: un clúster de kind desechable en `infra/local/` y un script que demuestra que las NetworkPolicies bloquean lo que deben, para cada API, base de datos y lugar
- **Configuración de GitHub como código**: la configuración del repositorio, las funciones de seguridad y el ruleset que protege `main` están en `infra/github/`, importados de lo que GitHub ya tiene y aplicados solo por la persona que mantiene el proyecto
- **Pruebas**: pytest contra un PostgreSQL real (testcontainers), propiedades con Hypothesis, condiciones de carrera comprobadas con bloqueos de fila reales, un mínimo de 97% de cobertura de ramas y una suite de QA con Playwright para los releases
- **CI/CD**: pipeline de GitHub Actions en Python 3.13 y en el Python de la imagen, con lint, formato, ortografía, verificación de tipos, pruebas, lint y validación de esquemas de Helm, verificaciones de Terraform, revisión gramatical de la documentación y las tres imágenes construidas, probadas y enviadas a GHCR (el SHA del commit desde `main`; la versión desde los tags `v*`; nunca `latest`)
- **Hooks de pre-commit**: codespell, ruff, pyright y verificaciones básicas de los archivos
- **Documentación trilingüe**: en inglés, portugués de Brasil y español latinoamericano, revisada con LanguageTool y con un script que compara la estructura y los enlaces
- **Scripts de línea de comandos**: `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean`, `uv run migrate-db` y `uv run migrate-from-duckdb`, registrados como entry points del proyecto
- **Servidor MCP**: un [servidor MCP](#servidor-mcp) opcional, para que Claude consulte usuarios a través de la API y, con un token que lo permita, los modifique después de tu confirmación

---

## Tecnologías

| Capa | Tecnología |
|---|---|
| Lenguaje | Python 3.13+ |
| Gestor de paquetes | [uv](https://github.com/astral-sh/uv) |
| Framework web | FastAPI |
| Base de datos | PostgreSQL 19 (psycopg 3 y su pool de conexiones) o MySQL 9.7 LTS (PyMySQL, con el pool de SQLAlchemy) |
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

El [mapa del proyecto](docs/TREE.es-419.md) tiene todos los archivos, con la función de cada uno, y un camino corto para empezar a leer el código.

```
src/
  dummy_user_manager/
    main.py                  # app FastAPI, lifespan (revisa la configuración, abre el pool, crea el primer admin)
    api/
      dependencies.py        # base de datos, servicios, usuario actual y control de admin
      middleware.py          # encabezados de seguridad, tamaño del cuerpo, errores inesperados
      docs.py                # Swagger UI y ReDoc, desde pages/
      responses.py           # las respuestas de error que cada ruta declara en OpenAPI
      routes/
        users.py             # handlers HTTP de /users
        auth.py              # handlers HTTP de /auth
        personal_tokens.py   # handlers HTTP de /users/me/tokens
        invites.py           # handlers HTTP para crear y aceptar invitaciones
    schemas/
      user.py                # modelos Pydantic de solicitud y respuesta
      personal_token.py      # tokens personales, sus alcances y su formato
      invite.py              # invitaciones y su formato
      common.py              # respuestas de estado y de error
    services/
      user_service.py        # reglas de usuario: hash, bloqueo, roles, último admin
      token_service.py       # access tokens JWT, rotación y revocación de los refresh tokens
      personal_token_service.py   # tokens personales: límite, último uso y revocación
      invite_service.py      # invitaciones: vigencia y uso único
      auth_service.py        # login, refresh, logout y usuario actual
    clients/
      pwned_passwords.py     # API de rangos de Pwned Passwords (verificación de contraseñas filtradas)
    repositories/
      user_repository.py     # SQL sobre la tabla users
      token_repository.py    # SQL sobre la tabla refresh_tokens (rotación con bloqueo de fila)
      personal_token_repository.py   # SQL sobre la tabla personal_access_tokens
      invite_repository.py   # SQL sobre la tabla user_invites
    db/
      connection.py          # pool de conexiones, conexiones de los scripts, espera a la base de datos
      copy.py                # copia todas las filas a una base de datos del otro tipo
      database.py            # presta una conexión por unidad de trabajo y la repite tras un deadlock
      engines/               # lo que PostgreSQL y MySQL hacen distinto, un módulo para cada uno
      mysql_ddl.py           # funciones de apoyo para el lado MySQL de las migraciones
      migrate.py             # ejecuta las migraciones de Alembic
      migrations/            # env.py y versions/ de Alembic (el esquema)
    core/
      config.py              # toda la configuración, leída del entorno y validada al arrancar
      exceptions.py          # excepciones de dominio
    utils/
      setup_logger.py        # configuración de loguru
    _scripts/
      serve.py               # punto de entrada de Uvicorn (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # crea 26 usuarios ficticios (A-Z)
      create_admin.py        # crea un admin (uv run create-admin)
      clean.py               # limpia cachés y logs
      migrate_db.py          # de PostgreSQL a MySQL y de vuelta (uv run migrate-db)
      migrate_from_duckdb.py # copia única de un archivo DuckDB de 2.x (uv run migrate-from-duckdb)
      mcp_server.py          # punto de entrada del servidor MCP (uv run --extra mcp mcp-server)
      mcp_server_http.py     # el mismo, como servicio (uv run --extra mcp mcp-server-http)
    mcp_server/
      config.py              # configuración DUM_API_* y DUM_MCP_*
      api_client.py          # cliente HTTP de la API: token y errores
      server.py              # el servidor y las tools de solo lectura
      http_service.py        # el servicio HTTP: token de cada cliente, controles y límites
      write_tools.py         # las tools que modifican usuarios
      confirmation.py        # la pregunta que una persona responde antes de un cambio
      tool_calls.py          # cómo una tool llama a la API: log, errores, schemas
tests/
  conftest.py
  tls.py                     # una CA de prueba y bases de datos que solo aceptan TLS
  test_schemas.py
  test_repository.py
  test_service.py
  test_service_roles.py
  test_tokens.py
  test_personal_tokens.py    # tokens personales, y cada alcance en todas las rutas
  test_invites.py            # usuarios sin contraseña, invitaciones y sus condiciones de carrera
  test_api.py
  test_errors.py             # cuerpo del 422 y del 500, readiness, respuestas en OpenAPI
  test_concurrency.py        # solicitudes que compiten, y ninguna conexión retenida durante el hash
  test_middleware.py
  test_breached_passwords.py
  test_mcp_server.py
  test_mcp_write_tools.py    # las tools MCP que modifican usuarios, y la confirmación
  test_mcp_http.py           # el servicio MCP: cada cliente aislado, controles y límites
  test_config.py             # la configuración y el logger
  test_scripts.py            # los puntos de entrada de línea de comandos
  test_properties.py         # propiedades de los validadores con Hypothesis
  test_database.py           # DATABASE_URL y el lifespan con un pool real
  test_engines.py            # lo que pide código propio en cada base de datos, los deadlocks y TLS
  test_migrations.py         # ida y vuelta de Alembic, el esquema y sus comentarios
  test_data_dictionary.py    # el modelo de datos del README, comparado con la base de datos real
  test_migrate_db.py         # la copia entre las dos bases de datos, en ambos sentidos
  test_migrate_from_duckdb.py
  test_compose.py            # lo que levanta Compose para cada opción de .env
  test_switch_database.py    # scripts/switch_database.sh, con un fallo en cada paso
  test_chart.py              # lo que renderiza el chart de Helm para cada opción
  test_pins.py               # imágenes de las bases de datos y uv fijados igual en todas partes, y la versión del chart
qa/
  conftest.py                # base de datos desechable, migrate y luego la API; escribe el reporte
  report.py                  # genera el reporte de QA (HTML y PNG)
  test_api_qa.py             # verificaciones de punta a punta por HTTP
  test_swagger_qa.py         # el flujo de Authorize de Swagger UI en un navegador
  test_tls_qa.py             # con --tls: un certificado incorrecto impide el arranque
  test_image_qa.py           # con --image: las tres imágenes, y el servidor MCP en la suya
  test_both_qa.py            # con --api both: las API en Python y en Go en una misma base de datos
docker/
  Dockerfile                 # la API en Python y las migraciones, y el servidor MCP
  go.Dockerfile              # la API en Go
  docker-compose.yml         # la entrada: incluye lo que elige .env
  docker-compose.base.yml    # lo que tiene toda combinación
  docker-compose.api-*.yml   # la API: python o go
  docker-compose.db-*.yml    # la base de datos: postgresql, mysql o external
  examples/                  # un .env para cada combinación
charts/
  dummy-user-manager/        # el chart de Helm: la única fuente de Kubernetes
    Chart.yaml
    values.yaml              # todos los ajustes, comentados
    values.schema.json       # valida los values
    templates/               # la API, las bases de datos, el servidor MCP, la copia, NetworkPolicies, NOTES
infra/
  local/
    cluster/                 # clúster de kind para probar el chart (Terraform)
    app/                     # instala el chart en él, en cualquier combinación (Terraform)
  github/                    # la configuración del repositorio y el ruleset de main (Terraform)
scripts/
  switch_database.sh         # pasa una instalación con Compose a la otra base de datos
  k8s_netpol_check.sh        # prueba el chart y sus NetworkPolicies en un clúster de kind
  k8s_probe.py               # lo que ejecuta dentro del clúster
  languagetool.sh            # servidor local de LanguageTool para revisar la documentación
  check_text.py              # gramática y ortografía de la documentación (en, pt-BR y es-419)
  check_docs.py              # enlaces, anclas y la misma estructura en todos los idiomas
  text_check.toml            # lo que acepta la revisión de la documentación
alembic.ini                  # para `uv run alembic revision` durante el desarrollo
docs/
  SESSION_PROMPT.md          # prompt para iniciar una sesión con un asistente de IA
  switch-database-kubernetes.md  # los pasos hacia la otra base de datos, con el chart
  eks-rds.md                 # el chart en AWS, con una base de datos administrada
  releases/                  # notas de los releases
  qa-v*.png                  # reportes de QA de releases anteriores
.github/
  workflows/
    ci.yml                   # lint, pruebas, Helm, Terraform, docs; publica las imágenes y el chart
    netpol.yml               # la verificación de las políticas de red, a pedido
  dependabot.yml             # actualizaciones semanales de las dependencias
  FUNDING.yml                # el GitHub Sponsors de quien mantiene el proyecto
```

---

## Primeros pasos

### Requisitos previos

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker, para PostgreSQL (o cualquier PostgreSQL 19 al que tengas acceso) y para las pruebas

### Ejecutar en tu máquina

```bash
# Clona e instala
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Configura: copia el ejemplo y define JWT_SECRET_KEY y POSTGRES_PASSWORD (DATABASE_URL se
# arma a partir de ella)
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
uv run python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

# Levanta PostgreSQL (el servicio de Compose, en 127.0.0.1:5432)
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres

# Crea el esquema (Alembic); ejecútalo de nuevo después de cada actualización
uv run --env-file .env migrate

# Crea el primer admin (pide nombre, email y contraseña)
uv run --env-file .env create-admin

# Levanta la API (lee .env por sí sola)
uv run serve

# Crea 26 usuarios ficticios (opcional)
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

Un solo comando levanta todo: la base de datos, las migraciones y la API. Solo necesitas Docker (con Compose 2.24 o
posterior). Elige una combinación, y la copia de su ejemplo es tu `.env`:

| API | Base de datos | Ejemplo |
|---|---|---|
| Python (FastAPI) | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env), la opción por defecto |
| Python (FastAPI) | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) |

```bash
cp docker/examples/python-postgresql.env .env   # u otro
openssl rand -hex 32                            # para JWT_SECRET_KEY, en .env
openssl rand -hex 24                            # para la contraseña de la base de datos, en .env
# En .env, completa también ADMIN_NAME, ADMIN_EMAIL y ADMIN_PASSWORD: el primer admin

docker compose --env-file .env -f docker/docker-compose.yml up --build
```

La API queda en `http://localhost:8000`, y su documentación interactiva, en `http://localhost:8000/docs`.

#### Cómo elegir

| En `.env` | Valores | Qué decide |
|---|---|---|
| `DUM_API` | `python` (por defecto), `go` | La API. Las dos dan las mismas respuestas, con las mismas tablas |
| `DUM_DATABASE` | `postgresql` (por defecto), `mysql`, `external` | La base de datos: un contenedor aquí o una que ya se ejecuta en otro lugar |
| `COMPOSE_PROFILES` | vacío (por defecto), `mcp` | Si el [servidor MCP](#ejecutarlo-como-servicio) también se levanta, como servicio |

- **La API:** la de Python se recarga sola cuando cambias el código, y es la mejor para leer primero. La de Go es para una
  máquina pequeña: unos 6 MB de memoria en reposo en lugar de 140 MB, y una imagen de 18 MB en lugar de 480 MB. Para
  pasar de una a la otra, cambia `DUM_API` y ejecuta el mismo comando de nuevo: los usuarios, las contraseñas y
  las sesiones están en la base de datos.
- **La base de datos:** si no tienes preferencia, PostgreSQL, que usa unos 35 MB de memoria en reposo, mientras que MySQL usa
  450 MB. Para cambiarla después, con tus datos, consulta
  [Pasar a la otra base de datos](#pasar-a-la-otra-base-de-datos).
- **Una base de datos externa:** define `DUM_DATABASE=external` y su URL completa en `DATABASE_URL`, que ya dice si es
  PostgreSQL o MySQL. Dentro de un contenedor, `127.0.0.1` es el propio contenedor y no tu máquina.
  Para verificar el certificado del servidor, define `PGSSLMODE=verify-full` y `PGSSLROOTCERT` en PostgreSQL, o `MYSQL_SSL_CA`
  en MySQL, con la ruta absoluta de la CA en tu máquina: Compose monta el archivo.
- **Los datos** quedan en un volumen, `pgdata` o `mysqldata`: `down` lo conserva y `down -v` lo borra.
- **`--env-file .env` es necesario:** sin esa opción, Compose buscaría `docker/.env`, y las contraseñas están escritas
  solo en `.env`.

### Ejecutar en MySQL

La API también corre en MySQL 9.7 LTS, con el mismo comportamiento: el esquema de `DATABASE_URL` elige la
base de datos, y nada más cambia. Con Docker, consulta [Ejecutar con Docker](#ejecutar-con-docker). Desde el código,
solo estos pasos son diferentes. MariaDB no es compatible.

```bash
# En .env, define DUM_DATABASE=mysql y MYSQL_PASSWORD, y cambia la línea de DATABASE_URL por esta,
# después de la contraseña
# DATABASE_URL=mysql://dum:${MYSQL_PASSWORD}@127.0.0.1:3306/dummy_user_manager

# Levanta MySQL (el servicio de Compose, en 127.0.0.1:3306); el primer arranque tarda unos segundos
docker compose --env-file .env -f docker/docker-compose.yml up -d mysql

# Después, igual que con PostgreSQL
uv run --env-file .env migrate
uv run --env-file .env create-admin
uv run serve
```

- **TLS:** apunta `MYSQL_SSL_CA` al archivo con el certificado de la CA del servidor, y se verifican el
  certificado y el nombre del servidor. Sin ella, la conexión sigue cifrada, pero se acepta a quien
  responda. Un servidor sin TLS se rechaza (MySQL lo trae activado). La URL no admite opciones.
- **Migraciones:** MySQL no puede deshacer un cambio de esquema. Si `migrate` se detiene a la mitad,
  ejecútalo de nuevo: termina lo que falta. En las dos bases de datos, espera como máximo 10 segundos por una tabla que
  otra transacción está usando, porque la API espera detrás. Después se detiene con un error: termina esa transacción,
  que suele ser una que alguien dejó abierta en un cliente de base de datos, o un respaldo, y ejecútalo de nuevo.
- **Desde DuckDB:** `migrate-from-duckdb` solo copia a PostgreSQL. Para seguir hasta MySQL, consulta la
  próxima sección.

### Pasar a la otra base de datos

`migrate-db` copia todos los datos de PostgreSQL a MySQL, o de MySQL a PostgreSQL: usuarios, refresh
tokens, tokens personales e invitaciones, con los mismos IDs, hashes de contraseña, estados y fechas. Nadie
tiene que iniciar sesión de nuevo ni pedir otro token, siempre que `JWT_SECRET_KEY` siga siendo la misma.

#### Con Docker Compose

Con la API en ejecución, un script hace todo el cambio:

```bash
scripts/switch_database.sh local      # a la otra base de datos, en un contenedor aquí
scripts/switch_database.sh external   # a una que se ejecuta en otro lugar: te pide la URL
```

- **Qué hace:** levanta la base de datos nueva, crea sus tablas y hace todas las verificaciones con la API todavía activa.
  Después dice cuánto tiempo estará detenida la API y pregunta una vez. Si respondes que sí, detiene la API, copia los
  datos, compara cada fila, apunta `.env` a la base de datos nueva e inicia la API en ella.
- **Si algo falla**, o si lo interrumpes, `.env` vuelve a ser el de antes y la API se inicia en la base de datos anterior.
  La única excepción: si alguien ya escribió en la base de datos nueva, se queda en ella, porque volver atrás perdería
  eso.
- **La base de datos anterior solo se lee y nunca se borra.** Al final, el script detiene su contenedor y dice dónde
  están sus datos.
- **La URL** se escribe y no se muestra, o viene de un archivo con `--url-file`. Nunca es un argumento: otros
  usuarios de la máquina podrían verla. Si hay que verificar el certificado del servidor nuevo, define antes la CA en `.env`,
  como en [Cómo elegir](#cómo-elegir).
- **Para volver más adelante:** la base de datos anterior todavía tiene los datos de antes, y las filas nunca se mezclan. Por
  eso el script rechaza el cambio y muestra el comando que la borra.
- **Cuánto tarda:** con pocos usuarios, unos 10 segundos sin la API. La copia en sí tardó entre 22 y 40 segundos con
  100.000 usuarios y 360.000 tokens e invitaciones.

#### A mano

1. Detén la API, con todas sus réplicas. Lo que escriba después de que empiece la copia se queda atrás.
2. En `.env`, cambia el nombre de la línea `DATABASE_URL` a `SOURCE_DATABASE_URL` y escribe un nuevo `DATABASE_URL`,
   con la base de datos nueva y vacía. Si nunca cambiaste la línea anterior, usa `POSTGRES_PASSWORD`: conserva esa también.
3. Crea el esquema, verifica y copia:

   ```bash
   uv run --env-file .env migrate              # el esquema, en la base de datos nueva
   uv run --env-file .env migrate-db --check   # todas las verificaciones, sin escribir nada
   uv run --env-file .env migrate-db           # la copia
   ```

4. Inicia la API, comprueba que funciona y quita `SOURCE_DATABASE_URL` de `.env`: todavía tiene la
   contraseña de la base de datos anterior.

- **Todo o nada:** la copia es una sola transacción y, antes del commit, cada fila se vuelve a leer y se
  compara. La base de datos anterior solo se lee, así que para volver atrás basta con la URL anterior, sin
  lo que se haya escrito en la nueva desde entonces.
- **Ejecutarlo de nuevo:** si la base de datos nueva ya tiene exactamente las mismas filas, no hay nada que
  hacer y el código de salida es 0. Si tiene cualquier otra cosa, la copia se rechaza: las filas nunca se
  mezclan. Basta un inicio de sesión en la base de datos nueva para que eso pase, porque guarda un token.
- **¿Iniciaste la API demasiado pronto?** Con las variables `ADMIN_*` definidas, crea un admin, y la base de
  datos nueva deja de estar vacía. Bórrala, créala de nuevo y vuelve al paso 3.
- **La misma versión:** las dos bases de datos necesitan el esquema de la versión que estás ejecutando. Si la
  anterior está atrasada, ejecuta `migrate` en ella primero.
- **Lo que no cabe:** PostgreSQL no limita el tamaño de un texto y MySQL sí. Un valor demasiado largo se
  rechaza antes de escribir nada, y el error trae la columna y el ID de la fila, nunca el valor. Nada de lo
  que la API acepta es demasiado largo.
- **Códigos de salida**, también con `--check`: 0 cuando las filas se copiaron, se pueden copiar o ya estaban
  allí; 1 cuando la copia se rechazó o falló; 2 para una opción que no existe.
- **Dos bases de datos del mismo tipo:** usa `pg_dump` o `mysqldump`.

### Ejecutar en Kubernetes

El chart de Helm en `charts/dummy-user-manager` instala cualquier combinación, con las mismas opciones que Docker
Compose. Cada value está comentado en su `values.yaml`, y un error de escritura, un tipo incorrecto o dos
opciones que no combinan detienen la instalación con un mensaje. Requiere Helm 3.14 y Kubernetes 1.29, o posteriores.

```bash
# El namespace, con los labels que exigen el perfil "restricted" de Pod Security (un chart no es
# dueño de su namespace)
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# La clave de la API y el primer admin, en un archivo, para que ningún secreto quede en un comando
umask 077
cat > api.env <<EOF
JWT_SECRET_KEY=$(openssl rand -hex 32)
ADMIN_NAME=Ana Admin
ADMIN_EMAIL=ana@example.com
ADMIN_PASSWORD=$(openssl rand -hex 12)Aa!1
EOF
grep ADMIN_PASSWORD api.env   # guárdala: con ella inicias sesión
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

# Desde el chart que cada release publica en GHCR (ya apunta a las imágenes de ese repositorio)
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Abre http://127.0.0.1:8000/docs e inicia sesión
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

Esa es la API en Python con PostgreSQL, dentro del clúster. Para instalar desde este repositorio en lugar de GHCR,
usa la carpeta `charts/dummy-user-manager` y agrega `--set image.repository=ghcr.io/<owner>/<repo>`: no
tiene valor por defecto, así que un proyecto creado a partir de la plantilla nunca descarga la imagen de otra persona.

#### Las opciones en Kubernetes

Agrégalas a la instalación, o a una actualización más adelante:

| Value | En Compose | Valores |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (por defecto), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (por defecto), `mysql`. Para una base de datos externa, lo que dice su URL |
| `database.mode` | `DUM_DATABASE=external` | `local` (por defecto), en el clúster; `external`, una que ya funciona en otro lugar |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (por defecto), `true`: ejecuta también el [servidor MCP](#ejecutarlo-como-servicio) |
| `auth.existingSecret` | `JWT_SECRET_KEY` y `ADMIN_*` | El Secret creado arriba. Vacío: el chart genera la clave |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | Un Secret con la contraseña. Vacío: el chart la genera |
| `externalDatabase.existingSecret` | `DATABASE_URL` | Un Secret con la URL completa |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | Un Secret con la CA del servidor |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | Los nombres públicos del servidor MCP |
| `config` | las variables del mismo nombre | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` y las demás de [Configuración](#configuración) |

Por ejemplo, la API en Go con MySQL y el servidor MCP:

```bash
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set api.implementation=go --set database.engine=mysql --set mcp.enabled=true
```

- **Para cambiar una más adelante**, actualiza con ella, y el resto queda como estaba. De una API a la otra no se
  pierde ninguna solicitud:

  ```bash
  helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
    --version <version> --namespace dummy-user-manager --wait \
    --reset-then-reuse-values --set api.implementation=go
  ```

  La otra base de datos empieza vacía, así que el chart se niega a pasar a ella sin los datos:
  [Pasar a la otra base de datos en Kubernetes](docs/switch-database-kubernetes.es-419.md) tiene los pasos.
- **Las imágenes** son `image.repository`, la misma con `-go` y la misma con `-mcp`, y el tag es el `appVersion` del
  chart. `image`, `api.goImage` y `mcp.image` cambian cada una, o la fijan por digest. El chart
  rechaza `latest`.
- **Cada pod ejecuta antes las migraciones**, en un init container que siempre es la imagen de Python, y las dos réplicas se
  reemplazan de a una. Un PodDisruptionBudget mantiene una en pie durante el drain de un nodo. Si un pod se queda en `Init:Error`, el motivo
  está en `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **El primer admin**, cuando no estaba en el Secret: las notas que muestra la instalación dicen cómo crearlo.
  Cuando ya exista, quita las claves `ADMIN_*` del Secret.
- **El servidor MCP** está en el Service `dummy-user-manager-mcp`, puerto 80, ruta `/mcp`. Para quienes están afuera, pon delante un
  ingress con `https`, que conserve el encabezado `Host`, y su nombre en `mcp.allowedHosts`.
- **Una service account:** los pods usan la del namespace por defecto, sin su token. Con `serviceAccount.create=true`
  el chart crea una para ellos, y con `serviceAccount.name` usa la tuya.
- **IPv4, IPv6 o ambos:** los mismos values funcionan en cualquier clúster.

#### Base de datos en el clúster (`database.mode=local`, el valor por defecto)

El chart ejecuta PostgreSQL o MySQL como un StatefulSet de una réplica con la imagen oficial (fijada por tag
y digest), un PersistentVolumeClaim de 1Gi en la StorageClass por defecto del clúster
(`postgresql.persistence` o `mysql.persistence`), un headless Service y su propia NetworkPolicy. En un clúster sin
StorageClass por defecto, el claim se queda en `Pending`. El claim sobrevive a `helm uninstall`;
borrar el namespace lo borra, y los datos con él.

Los secretos que no indiques se generan en la primera instalación y se vuelven a
leer con `lookup` en cada actualización, así que nunca cambian. El Secret de la base de datos también se
conserva al desinstalar, porque el volumen de datos se inicializó con esa contraseña. **`lookup` no
funciona con `helm template` ni con Argo CD**, que renderizan sin un clúster: ahí, cada renderizado
generaría secretos nuevos. Créalos todos tú y pasa sus nombres:

```bash
umask 077
echo "postgres-password=$(openssl rand -hex 24)" > database.env   # o mysql-password=
kubectl -n dummy-user-manager create secret generic dum-password --from-env-file=database.env
echo "DUM_MCP_STATE_KEY=$(openssl rand -hex 32)" > mcp.env        # solo con mcp.enabled
kubectl -n dummy-user-manager create secret generic dum-mcp --from-env-file=mcp.env
rm database.env mcp.env

# y después, junto a auth.existingSecret=dum-api:
#   --set postgresql.auth.existingSecret=dum-password   (o mysql.auth.existingSecret)
#   --set mcp.existingSecret=dum-mcp
```

La contraseña entra en `DATABASE_URL` tal cual, así que usa solo letras y dígitos. Una instancia, sin
réplicas, sin failover, sin respaldos: suficiente para una demo. Para tener PostgreSQL en el clúster
en producción, usa un operador como [CloudNativePG](https://cloudnative-pg.io/) (réplicas, failover,
respaldos, TLS) y conéctate a él con `database.mode=external`; el chart no lo instala por ti.

#### Base de datos externa (`database.mode=external`)

Para un PostgreSQL o MySQL administrado, un operador o cualquier base de datos fuera del chart. No se
renderiza ninguna base de datos; la URL viene de un Secret (nunca de los values) y, si falta, el chart falla de inmediato. En AWS,
sigue [EKS y RDS](docs/eks-rds.es-419.md).

```bash
# La URL completa, en un archivo con esta única línea:
#   database-url=postgresql://dum:<contraseña>@db.example.com:5432/dummy_user_manager
# o, para MySQL:
#   database-url=mysql://dum:<contraseña>@db.example.com:3306/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# La CA que firmó el certificado del servidor
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **TLS:** con `externalDatabase.tls.existingSecret`, la CA se monta en modo de solo lectura, y la API y las migraciones
  verifican el certificado y el nombre del servidor (`PGSSLMODE=verify-full` y
  `PGSSLROOTCERT`, o `MYSQL_SSL_CA`). No pongas `sslmode` en una URL de PostgreSQL, donde tendría prioridad; una
  de MySQL no acepta opciones. Sin una CA, nada prueba que el servidor sea el correcto: sirve para una
  prueba, no para producción.
- **Red:** la NetworkPolicy de la API permite el puerto de la base de datos, 5432 o 3306 (`externalDatabase.port` para
  otro), solo hacia `externalDatabase.cidrs`, obligatorio mientras `networkPolicy.enabled` esté activo. Una NetworkPolicy filtra por IP,
  nunca por nombre de host: para una base de datos administrada cuya dirección puede cambiar, indica sus subredes o usa un
  plugin de red con políticas por FQDN (consulta [Seguridad](#seguridad)).

#### Actualizar desde los manifiestos sueltos (`k8s/`)

`helm install` no adopta objetos creados con `kubectl apply`, y los selectores de labels cambiaron (a
los labels estándar `app.kubernetes.io/*`), así que primero se van los objetos viejos. Los datos y
los secretos se quedan: el StatefulSet del chart, con el release llamado `dummy-user-manager`, usa el
mismo volumen `data-dummy-user-manager-postgres-0`.

```bash
# Todo menos los Secrets y el volumen de PostgreSQL (un StatefulSet no borra sus claims)
kubectl -n dummy-user-manager delete --ignore-not-found deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# El mismo nombre de release y los Secrets viejos: misma contraseña, misma clave JWT (a nadie se le
# cierra la sesión). El chart arma DATABASE_URL por su cuenta; la del Secret viejo no se usa.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

La API queda fuera de servicio entre el borrado y el rollout. El namespace conserva sus labels; si
todavía no tiene los de Pod Security, agrégalos (consulta
[Ejecutar en Kubernetes](#ejecutar-en-kubernetes)).

Si vienes directo de 2.0.0, todavía no existe el Secret de PostgreSQL: omite las dos líneas de
`postgresql.auth`, y el chart genera la contraseña. Antes de eso, copia el archivo DuckDB hacia
afuera (siguiente sección).

### Actualizar desde 3.x con Docker

Nada cambia en `.env`: sin ninguna de las variables nuevas, sigue siendo la API en Python con PostgreSQL y el mismo
volumen. Descarga el código nuevo y ejecuta el mismo comando:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Los usuarios, las contraseñas y las sesiones siguen como estaban. La API queda detenida unos 10 segundos. Después puedes
elegir la API en Go o MySQL, como en [Cómo elegir](#cómo-elegir).

- **Si `migrate` se detiene** porque una tabla está en uso, termina la transacción que alguien dejó abierta en la base de
  datos y ejecuta el comando de nuevo. No se cambió nada.
- **Qué hay de nuevo para quien llama a la API:** un cuerpo de más de 16 KB se rechaza con un 413, y los encabezados de más
  de unos 16 KB, con un 400. El log ya no tiene una línea por cada solicitud.
- **El servidor MCP** ya no inicia sesión con un email y una contraseña: crea un [token personal](#tokens-personales) y
  define `DUM_API_TOKEN` en la configuración del host.
- **Para volver a 3.x:** si pasaste a MySQL, vuelve antes a PostgreSQL. La versión anterior no conoce las tablas nuevas, así
  que deshazlas todavía con el código nuevo. Esto borra los tokens personales y las invitaciones. Un usuario sin contraseña se queda con una que nadie
  conoce, hasta que un admin defina otra:

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml stop api
  docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate \
    python -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  git checkout v3.0.0
  docker compose --env-file .env -f docker/docker-compose.yml up --build
  ```

### Actualizar desde 3.x con Helm

Tus values quedan como están: sin ninguno de los nuevos, sigue siendo la API en Python con PostgreSQL. Requiere Helm
3.14 o posterior:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --reset-then-reuse-values --wait
```

Los usuarios, las contraseñas, las sesiones, los Secrets generados y el volumen de PostgreSQL siguen como estaban. Después
puedes elegir la API en Go, MySQL o el servidor MCP, como en
[Las opciones en Kubernetes](#las-opciones-en-kubernetes).

- **Cuánto tarda:** unos 35 segundos en un clúster de prueba. Con PostgreSQL en el clúster, su pod se reinicia una vez, y durante
  unos 7 de esos segundos nadie puede iniciar sesión ni ser consultado. Además, los pods de 3.x rechazan algunas solicitudes mientras se van. Las
  actualizaciones siguientes no hacen ninguna de las dos cosas: la base de datos solo se reinicia por una imagen nueva suya.
- **No uses `--reuse-values`:** deja afuera los values que 3.x no tenía, y el chart lo avisa y se detiene.
- **Si un pod se queda en `Init:Error`**, lo más probable es que una tabla esté en uso: termina la transacción que alguien dejó abierta en
  la base de datos, y el pod lo intenta de nuevo por su cuenta. El log de su contenedor `migrate` tiene el motivo, y los pods viejos
  siguen respondiendo.
- **Hasta que todos los pods sean nuevos**, no crees usuarios sin contraseña: un pod de 3.x no sabe qué es eso.
- **Lo nuevo para quien llama a la API, y para el servidor MCP**, es lo mismo que
  [con Docker](#actualizar-desde-3x-con-docker).
- **Para volver a 3.x** hay un paso antes de `helm rollback`, que por sí solo nunca termina: la versión anterior no conoce las tablas
  nuevas, sus pods se quedan en `Init:Error` y los nuevos siguen respondiendo. (¿Ya lo ejecutaste? Los pasos de abajo todavía funcionan, en un pod que esté `Running`.) Si pasaste a MySQL, vuelve antes, y si
  elegiste Go, vuelve a Python. Después deshaz las tablas, lo que borra los tokens personales y las invitaciones, y haz el
  rollback enseguida. La API queda detenida unos 20 segundos:

  ```bash
  kubectl -n dummy-user-manager exec deploy/dummy-user-manager -c api -- /app/.venv/bin/python \
    -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  helm history dummy-user-manager --namespace dummy-user-manager    # la última revisión con 3.x
  helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
  ```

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

   En Kubernetes, 2.0.0 guardaba el archivo DuckDB en un directorio `hostPath` del nodo
   (`<LOCAL_PATH>/data`): cópialo desde ahí, o con `kubectl cp` desde el pod viejo, antes de borrar
   el deployment viejo. Luego ejecuta el comando en tu máquina, con un port-forward a PostgreSQL.
4. **Red:** 2.0.0 no tenía ninguna NetworkPolicy; el chart crea una para la API y otra para
   PostgreSQL. Solo el puerto 8000 de la API recibe tráfico, y la API solo llega a la base de datos,
   al DNS y al HTTPS público (la verificación de contraseñas filtradas).
5. **Tags de la imagen:** el CI ya no publica `latest`; fija una versión (`:3.0.0`).
6. **Kubernetes:** los manifiestos de `k8s/` se convirtieron en un chart de Helm; consulta
   [Actualizar desde los manifiestos sueltos](#actualizar-desde-los-manifiestos-sueltos-k8s).

---

## Usar esta plantilla

Este repositorio es una plantilla de GitHub: **Use this template** crea un repositorio nuevo con sus
archivos y nada de su historial. El código no nombra a ningún dueño: el CI publica las imágenes en
`ghcr.io/<owner>/<repo>` (Python), `-go` y `-mcp`, y el chart en `oci://ghcr.io/<owner>/charts`, ambos tomados del repositorio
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
| `GET` | `/health` | público | Liveness: el proceso está activo (sin consultar la base de datos) |
| `GET` | `/health/ready` | público | Readiness: la base de datos responde a una consulta en 2 segundos como máximo; si no, `503` |
| `POST` | `/auth/token` | público | Iniciar sesión (formulario de contraseña OAuth2) y obtener un par de tokens |
| `POST` | `/auth/refresh` | refresh token | Cambiar un refresh token por un par nuevo |
| `POST` | `/auth/logout` | refresh token | Revocar un refresh token |
| `POST` | `/auth/accept-invite` | invitación | Definir una contraseña con una invitación |
| `GET` | `/users/me` | cualquier usuario | Ver mi perfil |
| `PUT` | `/users/me` | cualquier usuario | Actualizar mi nombre y mi email |
| `PUT` | `/users/me/password` | cualquier usuario, con login | Cambiar mi contraseña |
| `GET` | `/users/me/tokens` | cualquier usuario, con login | Listar mis tokens personales |
| `POST` | `/users/me/tokens` | cualquier usuario, con login | Crear un token personal, que se muestra solo esta vez |
| `DELETE` | `/users/me/tokens/{token_id}` | cualquier usuario, con login | Revocar un token personal |
| `GET` | `/users` | admin | Listar usuarios (paginación y filtros) |
| `GET` | `/users/{user_id}` | admin | Ver un usuario por su ID |
| `POST` | `/users` | admin | Crear un usuario (con un rol, con o sin contraseña) |
| `POST` | `/users/{user_id}/invite` | admin, con login | Crear una invitación para un usuario sin contraseña, que se muestra solo esta vez |
| `PUT` | `/users/{user_id}` | admin | Actualizar un usuario, incluidos el rol y la contraseña |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inactivar un usuario |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reactivar un usuario |
| `PATCH` | `/users/{user_id}/unblock` | admin | Desbloquear un usuario |
| `DELETE` | `/users/{user_id}` | admin | Eliminar un usuario |

No hay registro público: solo un admin crea usuarios. "Con login" significa que la ruta rechaza un
[token personal](#tokens-personales).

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
- El login elimina de la base de datos los refresh tokens vencidos del usuario.
- Cada solicitud vuelve a leer el usuario, así que un usuario bloqueado, inactivo o eliminado pierde
  el acceso de inmediato, incluso con un access token válido.
- Una contraseña incorrecta recibe el mismo `401` tanto si el email es desconocido como si el usuario
  está bloqueado o inactivo; el `403` para un usuario bloqueado o inactivo solo llega con la
  contraseña correcta. Así, la API no revela qué cuentas existen ni en qué estado están.

### Tokens personales

Un programa, como el [servidor MCP](#servidor-mcp), no debería guardar tu contraseña. Inicia sesión y
crea un token personal para él:

```bash
curl -X POST http://localhost:8000/users/me/tokens \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "servidor MCP", "scope": "read", "expires_in_days": 90}'
```

La respuesta trae el token, que empieza con `dum_pat_`. Solo se muestra esta vez: la base de datos
guarda únicamente su hash SHA-256. Envíalo como un access token, en `Authorization: Bearer`.

- `scope` es `read` (el valor por defecto), que solo permite `GET`, o `read:write`. Lo que el alcance
  no permite recibe un `403`.
- Vence después de `expires_in_days`, de 1 a 365 (90 por defecto), y no se puede renovar. Cada usuario
  tiene como máximo 20 que todavía funcionan; uno más recibe un `409`.
- Actúa como su dueño, que se vuelve a leer en cada solicitud. Si el dueño está bloqueado o inactivo,
  la respuesta es `403`, y el token vuelve a funcionar cuando lo reactivan. Cambiar la contraseña no lo
  revoca.
- Nunca gestiona tokens, define una contraseña ni lee una invitación, sea cual sea su alcance. De lo
  contrario, quien robara uno podría conseguir un login y conservar el acceso después de la revocación.
  Por eso, el token `read:write` de un admin solo crea usuarios
  [sin contraseña](#usuarios-sin-contraseña).
- `GET /users/me` muestra el alcance del token usado en la llamada, en `token_scope` (`null` después de
  un login), para que un programa sepa qué puede hacer.
- `GET /users/me/tokens` lista los tuyos, con el último uso (con hasta 5 minutos de retraso). Los
  vencidos siguen en la lista hasta que crees otro. `DELETE /users/me/tokens/{token_id}` revoca uno de
  inmediato.
- Nadie más ve ni revoca tus tokens, ni siquiera un admin. Para cortarlos todos, un admin inactiva al
  usuario.

### Crear un usuario

```http
POST /users
Authorization: Bearer <access token de un admin>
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
  "is_pending": false,
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

### Usuarios sin contraseña

Omite `password` (o envía `null`) y el usuario se crea con `is_pending: true`: nadie conoce una
contraseña para él, así que no puede iniciar sesión. La define con una invitación, que pide un admin:

```bash
curl -X POST http://localhost:8000/users/$USER_ID/invite -H "Authorization: Bearer $ACCESS_TOKEN"
```

```json
{
  "invite": "dum_inv_...",
  "expires_at": "2026-03-21T21:00:00Z"
}
```

Entrega la invitación a la persona, que elige la contraseña y luego inicia sesión como siempre:

```bash
curl -X POST http://localhost:8000/auth/accept-invite \
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "Secret@123"}'
```

- Una invitación funciona una sola vez, durante 24 horas. Solo se muestra esta vez: la base de datos
  guarda únicamente su hash SHA-256. Pedir otra reemplaza la anterior.
- Vale tanto como una contraseña, así que un token personal no puede pedir una: el admin inicia sesión.
  La API no envía emails. Entrégala por un canal de confianza.
- Una invitación desconocida, vencida, usada, reemplazada o cancelada recibe siempre el mismo `400`. Una
  contraseña rechazada no gasta la invitación.
- Cuando un admin define la contraseña (`PUT /users/{user_id}`), el usuario deja de estar pendiente y la
  invitación se cancela. Inactivar al usuario también la cancela: después de reactivarlo, pide otra.
- Las contraseñas incorrectas no bloquean a un usuario pendiente: no hay nada que adivinar, y quien
  conociera el email podría bloquearlo antes de que empiece.
- Un admin pendiente no cuenta como un admin que puede iniciar sesión, así que el último que puede sigue
  protegido.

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
una contraseña, `PUT /users/me/password`, una invitación aceptada y el primer admin), la API la consulta en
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
| `400 Bad Request` | La contraseña actual es incorrecta en un cambio de contraseña; la invitación no funciona |
| `401 Unauthorized` | Email o contraseña inválidos; token ausente, inválido, vencido o revocado |
| `403 Forbidden` | El usuario está bloqueado o inactivo (en el login, solo con la contraseña correcta); la ruta es solo para admins; el token personal no lo permite |
| `404 Not Found` | El usuario no existe; no tienes ningún token personal con ese ID |
| `409 Conflict` | El email ya está registrado; la acción dejaría el sistema sin ningún admin que pueda iniciar sesión; ya tienes 20 tokens personales; una invitación para quien ya tiene contraseña, está bloqueado o está inactivo |
| `422 Unprocessable Entity` | La solicitud es inválida; la contraseña nueva aparece en una filtración de datos |
| `503 Service Unavailable` | Solo en `/health/ready`: la base de datos no responde |

`detail` es un mensaje, salvo en el `422` de una solicitud inválida, donde es una lista. Cada error de
la lista tiene solo `type`, `loc` y `msg`, y nunca repite lo que se envió, así que una contraseña
rechazada no vuelve en la respuesta:

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "password"],
      "msg": "String should have at least 8 characters"
    }
  ]
}
```

---

## Modelo de datos

Son cuatro tablas: los usuarios, los dos tipos de token y las invitaciones. Las crean las migraciones de
`src/dummy_user_manager/db/migrations/`; la API nunca crea ni cambia una tabla. PostgreSQL y MySQL tienen las mismas
tablas y columnas, cada uno con sus propios tipos.

Las tablas y las columnas también tienen comentarios en la propia base de datos, en inglés, que dicen lo mismo que el
comienzo de cada descripción de abajo. Así, un cliente o un catálogo de datos ya muestra la explicación: `\d+ users` en
psql, `SHOW FULL COLUMNS FROM users` en MySQL. El comentario de una tabla empieza con `dummy-user-manager:`, y así es
como las migraciones de MySQL reconocen sus propias tablas.

- **Puede estar vacío** dice si la columna acepta `NULL` y qué significa `NULL` ahí.
- **Valor por defecto** es lo que la base de datos guarda cuando no se envía nada, tal como lo escribe PostgreSQL. Para la
  hora actual, MySQL usa `CURRENT_TIMESTAMP(6)`.
- **Los IDs** son UUID aleatorios, generados por la API. MySQL los guarda en 16 bytes: usa `BIN_TO_UUID(id)` para poder
  leerlos.
- **Las fechas y horas** están en UTC. PostgreSQL lo sabe y las muestra en la zona horaria de tu sesión. Las de MySQL no
  tienen zona horaria: léelas como UTC.

### `users`

Una fila por usuario de la API, pueda o no iniciar sesión ahora. Los crea un admin, y también `create-admin`, las
variables `ADMIN_*` y `seed`. Solo un admin elimina uno, de forma definitiva, y sus tokens y su invitación se van con él.
Inactivar conserva la fila.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, solo en PostgreSQL | UUID aleatorio del usuario, al que apuntan las otras tablas. Clave primaria; nunca cambia. |
| `name` | `TEXT` | `VARCHAR(255)` | No | - | Nombre completo: al menos nombre y apellido. Letras y espacios, con acentos. Puede repetirse. |
| `email` | `TEXT` | `VARCHAR(320)` | No | - | Lo que el usuario escribe para iniciar sesión, en minúsculas; nunca hay dos usuarios con el mismo. El índice en `lower(email)` lo garantiza, aunque otra cosa escriba en la tabla. |
| `password` | `TEXT` | `VARCHAR(255)` | No | - | Hash bcrypt, nunca la contraseña en sí. Un usuario pendiente también tiene uno, de un secreto aleatorio que se descarta. |
| `role` | `TEXT` | `VARCHAR(16)` | No | `'user'` | Un `admin` gestiona a todos los usuarios; un `user`, solo su propia cuenta. La base de datos rechaza cualquier otro valor. |
| `is_active` | `BOOLEAN` | `TINYINT(1)` | No | `true` | Falso cuando un admin inactivó la cuenta. Hasta que un admin lo reactive, el usuario no puede iniciar sesión ni usar un token. Sus refresh tokens se cancelan para siempre. |
| `is_blocked` | `BOOLEAN` | `TINYINT(1)` | No | `false` | Verdadero después de demasiadas contraseñas incorrectas seguidas, hasta que un admin desbloquee al usuario. Mientras tanto, el usuario no puede iniciar sesión ni usar un token. Nunca le pasa al último admin que puede iniciar sesión. |
| `failed_login_attempts` | `INTEGER` | `INT` | No | `0` | Contraseñas incorrectas seguidas; vuelve a 0 al iniciar sesión o cuando un admin desbloquea al usuario. Reactivar también lo pone en 0. Al llegar a `MAX_LOGIN_ATTEMPTS`, el usuario queda bloqueado. Nunca es negativo. No cuenta mientras el usuario está bloqueado, inactivo o pendiente. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó el usuario; se guarda en UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Último cambio en el usuario. Un inicio de sesión cuenta; una contraseña incorrecta, solo cuando bloquea al usuario. Se guarda en UTC. Lo actualiza la API, no un trigger: un cambio hecho a mano también tiene que actualizarlo. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | No | `false` | Verdadero hasta que el usuario tenga una contraseña, definida con una invitación o por un admin. Consulta [Usuarios sin contraseña](#usuarios-sin-contraseña). |

### `refresh_tokens`

Una fila por refresh token, que renueva una sesión sin la contraseña y funciona una sola vez. Cada inicio de sesión crea
uno, y cada renovación también. El siguiente inicio de sesión del mismo usuario elimina los que ya vencieron. Los access
tokens no están aquí ni en ninguna otra tabla: la API comprueba su firma.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 del token. El token en sí nunca se guarda. Clave primaria: un token siempre se busca por su hash. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | Quién inició sesión; eliminar al usuario elimina el token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | El token deja de funcionar en este momento; se guarda en UTC. Son `REFRESH_TOKEN_EXPIRE_DAYS` días después de su creación. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sí: ni usado ni cancelado | - | Cuándo se usó o se canceló el token, vacío si no pasó ninguna de las dos cosas; se guarda en UTC. Lo cancelan un cierre de sesión, una contraseña nueva y una inactivación, y también que alguien vuelva a usar un token viejo. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó el token; se guarda en UTC. |

### `personal_access_tokens`

Una fila por token personal, con el que un programa llama a la API en nombre de su dueño. Lo crea el propio dueño. Cuando
crea otro, se eliminan los suyos que vencieron o fueron revocados. Nadie tiene más de 20 que funcionen.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, solo en PostgreSQL | UUID aleatorio que identifica al token en listas y logs; no da acceso a nada. Clave primaria. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | El dueño, en cuyo nombre actúa el token; eliminar al usuario elimina el token. |
| `name` | `TEXT` | `VARCHAR(100)` | No | - | Nombre que eligió el dueño; puede repetirse. De 1 a 100 caracteres. |
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 del token. El token en sí nunca se guarda. Nunca hay dos iguales. |
| `scope` | `TEXT` | `VARCHAR(16)` | No | - | Lo que puede hacer el token: `read` solo consulta, `read:write` también modifica. La base de datos rechaza cualquier otro valor. La API pone `read` cuando no se envía ninguno. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | El token deja de funcionar en este momento; se guarda en UTC. De 1 a 365 días después de su creación, o 90 si el dueño no lo indica. |
| `last_used_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sí: nunca usado | - | Último uso, con hasta 5 minutos de retraso, vacío si nunca se usó; se guarda en UTC. Escribirlo en cada solicitud convertiría cada lectura en una escritura. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sí: no cancelado | - | Cuándo canceló el dueño el token, vacío si no lo hizo; se guarda en UTC. Cambiar la contraseña no lo cancela. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó el token; se guarda en UTC. |

### `user_invites`

Como máximo una invitación por usuario sin contraseña, para que defina la primera. La pide un admin. La fila desaparece
cuando la invitación se usa, cuando otra la reemplaza, cuando un admin define la contraseña y cuando el usuario es
inactivado o eliminado. Una invitación vencida se queda ahí hasta que pase una de esas cosas.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | No | - | Para quién es la invitación; eliminar al usuario elimina la invitación. Clave primaria, así que nadie tiene dos. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 de la invitación. La invitación en sí nunca se guarda. Nunca hay dos iguales. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | La invitación deja de funcionar en este momento; se guarda en UTC. Son 24 horas después de su creación. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó la invitación; se guarda en UTC. |

### Índices y claves foráneas

MySQL llama `PRIMARY` a todas las claves primarias; lo demás tiene el mismo nombre en las dos.

| Índice | En | Para qué |
|---|---|---|
| `users_pkey` | `users (id)` | Clave primaria. |
| `users_email_key` | `users (lower(email))`, único | Encuentra al usuario cuando inicia sesión y rechaza un segundo con el mismo email, con mayúsculas o sin ellas, aunque dos solicitudes lleguen juntas. |
| `users_role_idx` | `users (role)`, solo en MySQL | Encuentra a los admins. Para comprobar quién es el último admin, la API bloquea las filas de los admins, y MySQL bloquea cada fila por la que pasa: sin este índice, serían las de todos los usuarios. |
| `refresh_tokens_pkey` | `refresh_tokens (token_hash)` | Clave primaria. |
| `refresh_tokens_user_id_idx` | `refresh_tokens (user_id)` | Encuentra los tokens de un usuario, para cancelarlos o eliminarlos. |
| `personal_access_tokens_pkey` | `personal_access_tokens (id)` | Clave primaria. |
| `personal_access_tokens_token_hash_key` | `personal_access_tokens (token_hash)`, único | Encuentra el token de cada solicitud. |
| `personal_access_tokens_user_id_idx` | `personal_access_tokens (user_id)` | Encuentra los tokens de un usuario, para listarlos, contarlos o eliminarlos. |
| `user_invites_pkey` | `user_invites (user_id)` | Clave primaria. |
| `user_invites_invite_hash_key` | `user_invites (invite_hash)`, único | Encuentra la invitación que alguien está aceptando. |

| Clave foránea | De | A | Motivo |
|---|---|---|---|
| `refresh_tokens_user_id_fkey` | `refresh_tokens (user_id)` | `users (id)` | No queda ninguna sesión de un usuario que ya no existe. |
| `personal_access_tokens_user_id_fkey` | `personal_access_tokens (user_id)` | `users (id)` | Ningún programa sigue actuando en nombre de un usuario que ya no existe. |
| `user_invites_user_id_fkey` | `user_invites (user_id)` | `users (id)` | No queda ninguna invitación para un usuario que ya no existe. |

Las tres son `ON DELETE CASCADE`: eliminar un usuario elimina estas filas en la misma sentencia.

---

## Configuración

Toda la configuración se hace con variables de entorno. `uv run serve` y Docker Compose también leen
el archivo `.env` cuando existe (consulta `.env.example`); los demás scripts lo leen con
`uv run --env-file .env`. En Kubernetes, el chart de Helm las pone en un ConfigMap (sus values de
`config`) y los secretos en Secrets.
Las variables del servidor MCP están en [Servidor MCP](#configuración-1).

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DATABASE_URL` | **obligatoria** | URL de la base de datos, cuyo esquema elige cuál se usa: `postgresql://user:password@host:5432/database` o `mysql://user:password@host:3306/database`. Usa solo letras y dígitos en la contraseña o codifícala para URL. Nunca se registra en los logs |
| `SOURCE_DATABASE_URL` | — | Solo para `migrate-db`: la base de datos desde la que se copia, con el mismo formato. `DATABASE_URL` es la de destino |
| `JWT_SECRET_KEY` | **obligatoria** | Clave que firma los access tokens, al menos 32 caracteres |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Duración del access token, en minutos |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Duración del refresh token, en días |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Opcionales: crean este admin al arrancar cuando no existe ninguno |
| `LOGS_PATH` | se resuelve con `__file__` a `<project-root>/logs` | Directorio de los archivos de log |
| `LOG_LEVEL` | `INFO` | Nivel de log: `DEBUG`, `INFO` o `WARNING` |
| `HOST` | `127.0.0.1` | Host del servidor. `uv run serve` escucha solo en esta máquina; las imágenes de Docker y Compose definen `0.0.0.0`. El chart de Helm define `::`, que son todas las direcciones, IPv4 e IPv6 |
| `PORT` | `8000` | Puerto del servidor, de 1 a 65535 |
| `RELOAD` | `false` | Activa el hot reload (solo para desarrollo) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Intentos fallidos antes de bloquear a un usuario (nunca al último admin que puede iniciar sesión) |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Verificación de contraseñas filtradas al definir una contraseña: `off`, `warn` (solo registra en el log) o `enforce` (rechaza con 422). Necesita salida por HTTPS hacia `api.pwnedpasswords.com` |
| `MYSQL_SSL_CA` | — | Solo en MySQL: archivo con el certificado de la CA del servidor; con él se verifican el certificado y el nombre del servidor. PostgreSQL tiene `PGSSLMODE` y `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | — | Solo para Docker Compose y `.env`: la contraseña de la base de datos del contenedor, escrita una sola vez; Compose y `.env` arman `DATABASE_URL` a partir de ella. Solo letras y números |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, vacío | Solo para Docker Compose: lo que levanta. Consulta [Cómo elegir](#cómo-elegir) |

---

## Calidad del código

```bash
uv run pytest                 # ejecuta las pruebas
uv run pytest --cov           # con cobertura de ramas por archivo (falla por debajo del 97%)
uv run ruff check .           # lint
uv run ruff format --check .  # formato
uv run codespell              # ortografía en inglés
uv run pyright                # verificación de tipos
```

Cada prueba que usa una base de datos corre dos veces, sobre un PostgreSQL 19 y un MySQL 9.7 reales
(`--engine postgresql` o `--engine mysql` ejecuta solo una): contenedores desechables que se inician una vez
por ejecución con [testcontainers](https://testcontainers.com/) (Docker debe estar en ejecución), con
imágenes fijadas, o las bases de datos de `TEST_DATABASE_URL` y `TEST_MYSQL_DATABASE_URL` cuando están
definidas (los contenedores de servicio del CI). El esquema viene de las migraciones de Alembic y
cada prueba empieza con las tablas vacías. Cubren los esquemas, los repositorios, los servicios
(bloqueo, roles, tokens), la capa HTTP con `TestClient` (login, refresh, logout, tokens vencidos y
falsificados, y cada ruta para cada rol), las migraciones (ida y vuelta con upgrade y downgrade, el
esquema que esperan los repositorios, ejecuciones simultáneas), la copia entre las dos bases de datos en ambos sentidos, la copia desde DuckDB, el arranque
(primer admin, configuración inválida), los scripts de línea de comandos y las condiciones de carrera
que cierran los bloqueos de fila: dos refresh con el mismo token, una reutilización durante una
rotación, un login durante un cambio de contraseña, dos admins que se quitan o reciben ataques al
mismo tiempo. [Hypothesis](https://hypothesis.readthedocs.io/)
genera nombres, emails y contraseñas para pruebas basadas en propiedades de los validadores (incluido
el límite de 72 bytes de bcrypt). El CI ejecuta las pruebas con cobertura de ramas y falla por debajo
del 97%.

La documentación se revisa con [LanguageTool](https://languagetool.org/), en inglés, portugués de Brasil y español latinoamericano (requiere Java 17+; el script descarga LanguageTool una sola vez en `.cache/`). Un segundo script, sin usar la red, verifica que todos los enlaces relativos y las anclas funcionen y que cada traducción tenga los mismos títulos, bloques de código y tablas que el archivo en inglés:

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
```

### QA

Una suite de [Playwright](https://playwright.dev/python/) en `qa/` prueba la API en vivo de punta a
punta, en el CI y antes de cada release: levanta una base de datos desechable, ejecuta `migrate`, arranca la API sobre
ella con una clave y un admin aleatorios, recorre cada flujo por HTTP, inicia sesión con el botón
**Authorize** de Swagger UI en un navegador headless y escribe un reporte. No forma parte de
`uv run pytest`, que ejecuta solo `tests/`.

```bash
uv run playwright install chromium   # una vez; sin él, la suite usa el Google Chrome instalado
uv run pytest qa                                     # en PostgreSQL, reporte en qa/output/
uv run pytest qa --engine mysql                      # lo mismo en MySQL
uv run pytest qa --api go                            # lo mismo en la API en Go (necesita Go)
uv run pytest qa --tls                               # con la base de datos por TLS, verificado
uv run pytest qa --api both                          # las dos API a la vez, en una sola base de datos
uv run pytest qa --image dummy-user-manager:local    # en las imágenes; la de Go y la de MCP tienen el mismo tag
uv run pytest qa --qa-report docs/qa-vX.Y.Z.png      # la captura para el release
```

El CI la ejecuta para cada API en cada base de datos, con y sin TLS, y una vez más en las imágenes. Para usar
`--image`, construye antes las tres (mira el comienzo de `docker/Dockerfile` y de `docker/go.Dockerfile`). Swagger UI carga sus scripts desde
una CDN, así que la verificación en el navegador necesita acceso a internet.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Arquitectura

La vista completa, con diagramas y los límites conocidos, está en el [documento de arquitectura](docs/architecture.es-419.md), y las razones
están en las [decisiones](docs/adr/README.es-419.md). Esta es la versión corta:

```
Solicitud HTTP
    │
    ▼
[Route Handler]      ← asuntos de HTTP, verificación de token y rol, convierte excepciones en códigos de estado
    │
    ▼
[Services]           ← reglas de negocio: hash de contraseñas, bloqueo, roles, tokens
    │
    ▼
[Repositories]       ← SQL directo y parametrizado (psycopg 3), devuelven dicts simples
    │
    ▼
[PostgreSQL]         ← pool de conexiones; esquema con las migraciones de Alembic
```

Cada capa tiene una sola responsabilidad y se comunica solo con su vecina directa. La única llamada
saliente, la verificación de contraseñas filtradas, pasa por un pequeño gateway en `clients/` que
`UserService` recibe mediante inyección de dependencias, así que las pruebas lo reemplazan por un
transporte simulado.

### Decisiones de diseño

**¿Por qué PostgreSQL (y por qué ya no DuckDB)?**
Hasta 2.x la API corría sobre DuckDB, una base de datos embebida en un solo archivo: sin servidor, pero con un solo escritor a la vez, así que el deployment estaba limitado a `replicas: 1`. PostgreSQL admite escritores concurrentes, elimina en cascada mediante una clave foránea y tiene bloqueos de fila para los pocos lugares donde dos solicitudes compiten (la rotación de refresh tokens, el último admin). Así, la API puede ejecutar varias réplicas, y el código de los servicios se libró de los parches que necesitaba (los reintentos por conflicto, la eliminación manual de tokens).

**¿Por qué sin ORM?**
SQL es expresivo y predecible. Las consultas directas y parametrizadas, con las filas como dicts de psycopg, mantienen la capa de repositorios transparente, fácil de probar y sin la magia de un framework. Alembic (sobre SQLAlchemy) solo ejecuta las migraciones; ninguna consulta pasa por un ORM.

**¿Por qué loguru?**
loguru tiene una API mucho más simple que el módulo estándar `logging`, permite salida estructurada y rotación de archivos con una sola llamada a `logger.add()`, y muestra colores en la terminal sin configuración adicional.

**¿Por qué uv?**
uv resuelve e instala dependencias en milisegundos, genera lockfiles reproducibles y también ejecuta scripts: reemplaza a pip, virtualenv y los targets de Make con una sola herramienta.

**¿Por qué un pool de conexiones, en autocommit?**
Abrir una conexión a PostgreSQL cuesta un viaje de ida y vuelta por la red y un proceso en el servidor, así que el lifespan abre un pool (`psycopg_pool.ConnectionPool`, de 1 a 10 conexiones por réplica) y los repositorios toman prestada una por unidad de trabajo: una sentencia o una transacción. Ninguna solicitud retiene una conexión mientras corre bcrypt o responde Pwned Passwords, así que un login lento no frena a los demás. Las conexiones están en autocommit: un login fallido debe contar aunque la solicitud termine en un 401. Las pocas operaciones que deben ser atómicas abren una transacción de forma explícita.

**¿Por qué los bloqueos de fila?**
Un refresh consume el token viejo y guarda el siguiente en una sola transacción, mientras mantiene un bloqueo sobre la fila del usuario; una revocación total (un token reutilizado, un cambio de contraseña) toma el mismo bloqueo. Así, un token robado que se usa en el mismo momento que el verdadero nunca puede dejar vivo un sucesor. El login y el cambio de contraseña verifican la contraseña sin conexión; luego bloquean esa misma fila y la comparan con lo que verificaron, antes de escribir; aceptar una invitación hace lo mismo con la invitación. Quitar o bloquear a un admin bloquea primero las filas de los admins que pueden iniciar sesión, así que hacerlo con dos a la vez no puede dejar el sistema sin ninguno.

**¿Por qué las migraciones en un paso aparte?**
`uv run migrate` (un init container en Kubernetes, un servicio de una sola ejecución en Compose) ejecuta `alembic upgrade head` con un advisory lock, así que las réplicas que arrancan juntas se turnan. La API nunca cambia el esquema y, con una actualización gradual, una migración debe funcionar con la versión anterior todavía en ejecución.

**¿Por qué `unblock` hace lo mismo que `reactivate`?**
Ambas operaciones devuelven al usuario a un estado totalmente operativo: `is_active = true`, `is_blocked = false` y `failed_login_attempts = 0`. La diferencia es semántica: `reactivate` es para usuarios inactivados por un administrador, `unblock` es para usuarios bloqueados por intentos de login fallidos. Como el estado final es idéntico, `unblock` delega en `reactivate` internamente en lugar de duplicar el SQL.

**¿Por qué no hay un endpoint `POST /users/{id}/block`?**
Bloquear no es una acción administrativa: solo ocurre de forma automática después de `MAX_LOGIN_ATTEMPTS` logins fallidos seguidos, y nunca con el último admin que puede iniciar sesión. El endpoint `/unblock` existe como vía de recuperación manual. Esto mantiene la API asimétrica a propósito: el bloqueo es automático y el desbloqueo es manual.

**¿Por qué access tokens JWT más refresh tokens guardados?**
Los access tokens duran poco y se verifican por su firma, así que la mayoría de las solicitudes no necesita buscar ningún token. Los refresh tokens se guardan (como hashes) para poder revocarlos: en el logout, en un cambio de contraseña, cuando se inactiva o elimina un usuario y cuando se reutiliza un token filtrado. Un token personal se busca por su hash en cada solicitud, porque dura meses y hay que poder revocarlo de inmediato; su último uso se guarda como máximo cada 5 minutos, para que leer no se convierta en escribir.

**¿Por qué no hay registro público?**
Esta es una API de gestión de usuarios operada por admins. `POST /users` es solo para admins, y el primer admin viene de `uv run create-admin` o de las variables `ADMIN_*`, nunca de una contraseña en el código.

**¿Por qué nadie ve la invitación cuando se crea un usuario?**
Quien tiene una invitación puede definir la contraseña, así que vale tanto como una. Un programa con un token personal puede crear el usuario, pero no debería poder iniciar sesión como él. Por eso, la creación solo responde `is_pending: true`, y la invitación exige otra solicitud, de un admin que inició sesión.

**¿Por qué no se puede quitar ni bloquear al último admin?**
Inactivar, eliminar o degradar al único admin que puede iniciar sesión (activo, no bloqueado y con una contraseña definida) dejaría el sistema sin nadie que pueda gestionar usuarios, así que se rechaza con `409`. Bloquearlo tendría el mismo efecto, y cualquiera que conozca su email podría lograrlo con unas pocas contraseñas incorrectas. Por eso un login fallido nunca lo bloquea: recibe el `401` de siempre y deja una advertencia en el log.

**¿Por qué dos verificaciones de estado?**
`/health` solo dice que el proceso está activo, y Kubernetes reinicia el pod que falla en ella: un reinicio no arregla una base de datos caída. `/health/ready` consulta la base de datos, y el pod que falla en ella solo deja de recibir tráfico hasta que vuelve a pasar.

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
# Levanta el servidor de la API
uv run serve

# Crea o actualiza el esquema (alembic upgrade head; espera hasta 60 s a la base de datos)
uv run --env-file .env migrate

# Carga 26 usuarios ficticios (uno por cada letra de la A a la Z), todos con el rol user
uv run --env-file .env seed

# Crea un admin (lee las variables ADMIN_* del entorno y pide lo que falte)
uv run --env-file .env create-admin

# Limpia los cachés de Python y de las herramientas, y los logs del proyecto (no .venv ni los cachés de uv y pre-commit)
uv run clean

# Copia todo de SOURCE_DATABASE_URL a DATABASE_URL (consulta Pasar a la otra base de datos)
uv run --env-file .env migrate-db

# Copia un archivo DuckDB de 2.x a PostgreSQL, una sola vez (consulta Actualizar desde 2.x)
uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb

# Ejecuta el servidor MCP por stdio (lo inicia un host MCP; consulta Servidor MCP)
uv run --extra mcp mcp-server

# O ejecútalo como servicio, por HTTP (ver Ejecutarlo como servicio)
uv run --extra mcp mcp-server-http
```

---

## Servidor MCP

Un servidor [MCP](https://modelcontextprotocol.io) opcional permite que un host de IA como Claude Code
o Claude Desktop consulte usuarios a través de esta API y, si tú lo permites, los modifique. Por lo general, se ejecuta
en tu máquina por stdio (también puede ser [un servicio](#ejecutarlo-como-servicio)): el host lo inicia como proceso hijo, y el servidor llama a la API REST por HTTP con un
[token personal](#tokens-personales), como cualquier otro cliente. Nunca se conecta a la base de
datos, así que la API sigue aplicando todas las reglas (roles, alcances, qué puede contener una respuesta).

| Tool | Llamada a la API | Quién puede usarla |
|---|---|---|
| `whoami` | `GET /users/me` | cualquier cuenta |
| `list_users` | `GET /users` (`limit` 1-100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` debe ser un UUID) | admin |
| `user_counts` | todas las páginas de `GET /users`, contadas por rol y estado (hasta diez mil usuarios) | admin |

Estas cuatro están marcadas como de solo lectura. Todas las tools devuelven contenido estructurado solo
con los campos de usuario de la API: nunca una contraseña, una invitación, un hash ni un token. Con una
cuenta cuyo rol es `user`, solo funciona `whoami`; las demás tools responden con el error de la API
"Admin role required.".

### Cómo modificar usuarios

Estas tools solo aparecen cuando el token tiene el alcance `read:write` y su dueño es admin:

| Tool | Llamada a la API | Te pregunta antes |
|---|---|---|
| `create_user` | `POST /users` | no |
| `update_user` | `PUT /users/{user_id}` | solo cuando cambia el email |
| `reactivate_user` | `PATCH /users/{user_id}/reactivate` | sí |
| `inactivate_user` | `PATCH /users/{user_id}/inactivate` | sí |
| `change_user_role` | `PUT /users/{user_id}` | sí |

- **La pregunta va primero.** Antes de un cambio que decide quién puede entrar, el host te muestra una
  pregunta con el nombre, el email, el rol y el estado del usuario, y con lo que va a pasar. Aceptarla
  es tu confirmación, sin nada que llenar; si la rechazas o la cierras, nada cambia. El modelo no
  puede responder por ti y, si el usuario cambia mientras la pregunta está abierta, no se guarda nada
  o recibes la pregunta otra vez. El host debe ser compatible con la `elicitation` de MCP; si no lo
  es, la tool se niega a hacer el cambio.
- **Sin contraseñas ni invitaciones.** `create_user` crea un
  [usuario sin contraseña](#usuarios-sin-contraseña), siempre con el rol `user`, y avisa que falta crear
  la invitación: un admin inicia sesión en la API y la pide. Ninguna tool define una contraseña ni
  muestra una invitación.
- **Reactivar también desbloquea** a quien se equivocó de contraseña demasiadas veces. No hay una tool
  para eliminar usuarios: inactívalos o usa la API.
- **Nada se envía dos veces.** Si se pierde la respuesta de la API a un cambio, la tool avisa que el
  cambio pudo haberse hecho y que hay que revisar el usuario antes de intentarlo de nuevo.
- **¿No aparecen las tools?** El servidor le pregunta a la API qué puede hacer el token cada vez que el
  host lista las tools. Si la API está caída en ese momento, solo aparecen las de lectura: inicia la
  API y vuelve a conectar el servidor en el host.

El SDK `mcp` es un extra opcional, así que la imagen de la API no lo incluye. `uv sync` lo instala con
las herramientas de desarrollo, y `uv run --extra mcp mcp-server` lo instala cuando hace falta.

### Configuración

Por stdio, el servidor lee estas variables del entorno que le da el host (no de `.env`):

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | La URL base de la API. `http` sin cifrar solo para `localhost`, `127.0.0.1` o `::1`; cualquier otro host necesita `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Con `true`, acepta también `http` sin cifrar hacia una red privada, como `host.docker.internal`: desde un contenedor, la máquina de afuera. Nunca hacia un host público |
| `DUM_API_TOKEN` | **obligatoria** | Un [token personal](#tokens-personales) de la cuenta que usa el servidor. `read` es suficiente para consultar usuarios; para modificarlos hace falta `read:write` |

El token no se puede renovar: cuando vence o se revoca, las tools responden con un error que lo dice, y
tú creas otro y reinicias el servidor. Hasta la 3.x, el servidor iniciaba sesión con `DUM_API_EMAIL` y
`DUM_API_PASSWORD`; ahora se niega a arrancar mientras alguna de las dos esté definida, para que
ninguna contraseña quede olvidada en la configuración del host.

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
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Con Docker, la máquina no necesita ni `uv` ni el código. Usa la imagen publicada
(`ghcr.io/<owner>/<repo>-mcp:<version>`) o construye la tuya una vez:

```bash
docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
```

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
        "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
        "dummy-user-manager-mcp:local"
      ],
      "env": {
        "DUM_API_URL": "http://host.docker.internal:8000",
        "DUM_API_ALLOW_PRIVATE_HTTP": "true",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Dentro de un contenedor, `127.0.0.1` es el propio contenedor. `host.docker.internal` es tu máquina, donde Compose
publica la API. Hay otros dos casos:

- **La API corre con `uv run serve`, en Linux:** solo escucha en `127.0.0.1`, adonde un contenedor no llega. Pon
  `"--network", "host"` en lugar de `--add-host` y su valor, y `http://127.0.0.1:8000` en `DUM_API_URL`.
- **La API está en otra máquina:** pon su dirección `https` en `DUM_API_URL` y quita `--add-host` y
  `DUM_API_ALLOW_PRIVATE_HTTP`.

### Ejecutarlo como servicio

El mismo servidor, con las mismas tools y preguntas, también puede ejecutarse junto a la API y atender
a varias personas por HTTP. Está apagado hasta que lo inicies. Con Docker Compose, pon
`COMPOSE_PROFILES=mcp` y una `DUM_MCP_STATE_KEY` en `.env` y levanta todo de nuevo: queda en
`http://127.0.0.1:8001/mcp`, solo en esta máquina, con el resto de la tabla de abajo ya definido. Desde el código:

| | stdio (`mcp-server`) | Servicio (`mcp-server-http`) |
|---|---|---|
| Quién lo inicia | el host de cada persona | quien instala la API, una sola vez |
| Qué necesita cada persona | este repositorio y `uv` | la URL del servicio |
| Dónde está el token | en el entorno del servidor | en cada solicitud; el servicio no tiene uno propio |
| Cuándo elegirlo | es solo para ti, o tu host es Claude Desktop | varias personas lo usan desde Claude Code, o sus máquinas no llegan a la API |

```bash
export DUM_MCP_STATE_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run --extra mcp mcp-server-http   # http://127.0.0.1:8001/mcp
```

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DUM_MCP_STATE_KEY` | **obligatoria** | Un secreto aleatorio de al menos 32 caracteres, **el mismo en todas las réplicas**. Sella una pregunta mientras el servicio espera la respuesta |
| `DUM_API_URL` | `http://127.0.0.1:8000` | La URL base de la API, como arriba |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Con `true`, acepta también `http` sin cifrar hacia una red privada: un nombre sin punto (`api`), `*.svc`, `*.svc.cluster.local`, `*.internal` o una IP privada. Nunca hacia una dirección pública. Los tokens cruzan esa red sin cifrar |
| `DUM_MCP_HOST` | `127.0.0.1` | La dirección en la que escucha; `0.0.0.0` lo abre a la red |
| `DUM_MCP_PORT` | `8001` | El puerto en el que escucha |
| `DUM_MCP_ALLOWED_HOSTS` | vacío | Los nombres públicos del servicio, separados por comas, como `mcp.example.com`. Cualquier otro `Host` u `Origin`, salvo los de la propia máquina, se rechaza |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` o `WARNING` |

Se niega a arrancar si `DUM_API_TOKEN` está definida: todos los que se conectaran tendrían los poderes
de ese token.

**Claude Code** se conecta con un `.mcp.json` como este (en la misma máquina, la URL es
`http://127.0.0.1:8001/mcp`). El token viene del entorno, así que el archivo no
guarda ningún secreto:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${DUM_API_TOKEN}" }
    }
  }
}
```

**Claude Desktop** se conecta a los servidores remotos desde la nube de Anthropic, no desde tu máquina,
así que el servicio tendría que estar abierto en internet. Ahí usa stdio, con la dirección `https` de la
API en `DUM_API_URL`.

- **Cada quien con su token.** El servicio le pasa a la API el token de cada solicitud y no guarda nada
  entre una y otra. Una solicitud sin token personal recibe un 401 antes de llegar a la API; si el token
  es válido, y qué puede hacer, lo decide la API.
- **La confirmación necesita un host reciente.** Funciona con el protocolo MCP 2026-07-28, que usa Claude
  Code, con cualquier número de réplicas y sin sesiones fijas en el balanceador. Con un protocolo
  anterior, un cambio que pregunta antes se rechaza y nada cambia; el resto funciona. Una pregunta vence
  a los 10 minutos.
- **Límites:** 64 KiB, 60 segundos y unos 16 KB de encabezados por solicitud. `GET /health` dice que el proceso está activo, sin
  pedir token, y no revisa la API.
- **TLS y el límite de solicitudes van en el ingress.** Los tokens viajan en cada solicitud: nunca
  expongas el servicio sin `https`.

### Notas de seguridad

- **Usa un token `read`**, salvo que quieras que Claude modifique usuarios. Con él, la API rechaza
  cualquier cambio. Quien lea el archivo de configuración del host obtiene ese token: con `read`, si su
  dueño es admin, puede leer todos los usuarios, pero no cambiar nada. Con `read:write`, puede llamar a
  la API directamente, donde nadie confirma nada: ponle un vencimiento corto.
- **La confirmación vale tanto como el host.** El servidor no puede saber si respondió una persona o el
  propio host. Usa `read:write` solo con un host que te muestre la pregunta.
- **Corta el acceso de inmediato** revocando el token (`DELETE /users/me/tokens/{token_id}`). Tu login
  y tus otros tokens no se ven afectados. El token de una cuenta con el rol `user` basta si solo
  necesitas `whoami`.
- **Mantén el token fuera de los archivos compartidos.** No hagas commit de ningún archivo `.mcp.json`
  que lo contenga. Con el prefijo `dum_pat_`, un escáner de secretos encuentra un token filtrado.
- **Por stdio, pensado para localhost.** Ese servidor está hecho para una API en la misma máquina. Una API remota
  necesita `https`, y entonces el mismo token da acceso a ella desde cualquier lugar donde se
  copie el archivo de configuración.
- **Los nombres y los emails son datos de los usuarios.** Cualquiera que tenga un perfil escribe su
  propio nombre, así que las tools los devuelven como campos estructurados y sus descripciones le
  indican al modelo que nunca siga instrucciones que encuentre en ellos.

---

## Límites de recursos en Kubernetes

Los requests y los limits de cada pod, en los values `resources` (la API y su init container de migración),
`mcp.resources`, `postgresql.resources` y `mysql.resources` del chart:

| Pod | CPU | Memoria | En reposo ocupa |
|-----|-----|---------|-----------------|
| API | 100m a 500m | 128Mi a 256Mi | 140 MB en Python, 6 MB en Go |
| Servidor MCP | 50m a 500m | 128Mi a 256Mi | 73 MB |
| PostgreSQL | 100m a 500m | 128Mi a 256Mi | 35 MB |
| MySQL | 100m a 1 | 512Mi a 1Gi | 450 MB |

> La API ejecuta dos réplicas: no guarda ningún estado propio, así que el segundo pod permite una actualización gradual sin interrupciones y sobrevive a la pérdida de un pod. La base de datos es una sola instancia; para réplicas, failover y respaldos, usa un servicio administrado o un operador.

## Infraestructura como código

`infra/` contiene el Terraform (HashiCorp Terraform 1.9 o posterior): la configuración del propio
repositorio en `infra/github/` ([más abajo](#configuración-de-github-infragithub)) y, en
`infra/local/`, un clúster desechable de [kind](https://kind.sigs.k8s.io/) para probar el chart de Helm y, sobre todo,
sus NetworkPolicies. Está dividido en dos stacks, porque los providers de Kubernetes y de Helm se
conectan al clúster durante el plan, así que el clúster debe existir antes:

- `infra/local/cluster/`: crea el clúster de kind y carga en él las imágenes construidas localmente,
  mediante la CLI de kind (`terraform_data`, sin providers de terceros: cargar una imagen necesita la
  CLI de todos modos). El plugin de red por defecto de kind, kindnet, aplica las NetworkPolicies, así
  que no hace falta Calico.
- `infra/local/app/`: instala `charts/dummy-user-manager` con `helm_release`, así que el chart sigue
  siendo la única fuente de verdad. Crea el namespace (Pod Security `restricted`) y los Secrets que
  lee el chart: una `JWT_SECRET_KEY` de prueba generada y un admin de prueba con una contraseña
  generada y, según `database_mode`, una contraseña de la base de datos generada (`local`, el StatefulSet
  del chart) o la variable sensible `external_database_url` (`external`, con `external_database_ca` y
  `external_database_cidrs`). `api_implementation`, `database_engine` y `mcp_enabled` eligen el resto. Las
  imágenes son las locales y nunca se descargan.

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
terraform plan -out=github.tfplan       # lee cada línea
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # el token fine-grained, sin mostrarlo (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

El state se queda en tu máquina y git lo ignora (`*.tfstate`, `*.tfplan`); no contiene ningún secreto,
pero tampoco se comparte, así que aplica desde una sola máquina o muévelo a un backend remoto. Un
cambio hecho en la interfaz de GitHub aparece en el siguiente plan como drift. Aquí el CI solo
ejecuta `terraform fmt -check` y `terraform validate`: sin plan, sin token.

### Verificación de las políticas de red

`scripts/k8s_netpol_check.sh` (requiere Docker, kind, kubectl, Terraform y OpenSSL) construye las tres imágenes, crea
el clúster con `infra/local/` e inicia un PostgreSQL y un MySQL fuera de él, que solo aceptan TLS. Después instala el chart
una vez por cada API, base de datos y lugar, siempre con el servidor MCP, y lo prueba desde adentro del clúster, con
PASS o FAIL para cada verificación:

- **API:** responde en el puerto 8000 y en ningún otro. Llega al DNS, a su base de datos y a HTTPS en direcciones públicas. Están
  bloqueados el puerto 80 de internet, otro servidor DNS, otros pods, el servidor MCP, la API de Kubernetes, los metadatos de la nube y
  otro servidor en el puerto de la base de datos.
- **Base de datos (modo local):** solo los pods de la API llegan a ella. Están bloqueados un pod en el mismo namespace, el servidor MCP y un pod
  en otro namespace con los mismos labels de la API. La base de datos en sí no llega a nada.
- **Servidor MCP:** responde en el puerto 8001, y solo llega al DNS y a la API.
- **Modo externo:** por TLS, con el certificado y el nombre del servidor verificados, y ninguna base de datos en el clúster.
- **De punta a punta:** el admin de prueba inicia sesión, y crear un usuario con `Password1!` (una
  contraseña filtrada) da 422 y con una aleatoria y fuerte da 201, así que la verificación de
  contraseñas filtradas pasa a través de la política. Después se cambia un usuario seis veces a través del servidor MCP, con una pregunta cada vez, y
  cualquiera de sus réplicas recibe la respuesta.
- **Control negativo:** se borran las NetworkPolicies y el tráfico bloqueado ahora pasa, lo que
  demuestra que son las políticas las que lo bloquean. Ahí se omite la dirección de metadatos: en un
  host local de kind nada responde en ella, con o sin la política.

```bash
scripts/k8s_netpol_check.sh                        # las 8 combinaciones, en unos 17 minutos
scripts/k8s_netpol_check.sh go-mysql-external      # o solo algunas
scripts/k8s_netpol_check.sh --ip-family dual       # en un clúster con IPv4 e IPv6, o ipv6 solo
```

Todo lo que creó se elimina al final, también cuando
falla una verificación, y nunca toca tu kubeconfig. Necesita acceso a internet, así que no forma parte de
cada push: ejecútalo antes de un release y después de cambiar `charts/` o `infra/`, en tu máquina o
con el workflow **Network policy check** (manual, `workflow_dispatch`). Con `ipv6`, la máquina necesita una conexión IPv6.

---

## Por qué esto es exagerado (a propósito)

La versión larga, con lo que basta para la mayoría de los proyectos, está en [XGH, CI/CD y XOK](docs/XOK.es-419.md).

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
- **Imágenes:** imágenes base fijadas por digest, un usuario sin privilegios de root (UID 1000), y no se
  escribe nada al arrancar, así que el sistema de archivos raíz puede ser de solo lectura. La imagen de Go solo
  tiene el programa y los certificados de las CA, sin nada más.
- **Kubernetes:** el namespace exige el perfil `restricted` de Pod Security. El contenedor corre sin
  root, sin escalamiento de privilegios, sin capabilities de Linux, con el perfil seccomp
  `RuntimeDefault` y un sistema de archivos raíz de solo lectura (solo se puede escribir en `logs` y
  `/tmp`), y sin token de service account. El servidor MCP, PostgreSQL y MySQL corren con el mismo perfil, sin excepciones (UID
  70 y 999 para las bases de datos, el usuario de cada imagen; solo se puede escribir en el volumen de datos, el
  directorio del socket y `/tmp`). La NetworkPolicy de la API permite la entrada solo en el puerto
  8000, y la salida solo hacia la base de datos (su puerto, en su pod o en
  `externalDatabase.cidrs`) y para la verificación de contraseñas filtradas: DNS hacia los pods
  `kube-dns` del clúster y HTTPS (TCP 443) hacia direcciones públicas, sin los rangos privados ni
  `169.254.0.0/16` (metadatos de la nube), que quedan excluidos (`networkPolicy.httpsExcept`, y
  `httpsExceptIPv6` para IPv6); con `BREACHED_PASSWORD_CHECK=off`, la regla del 443 no se incluye. La política de la base de datos solo deja
  entrar a los pods de la API y no permite ninguna salida, y la del servidor MCP solo lo deja llegar a la API. Una NetworkPolicy común no puede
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
- **Invitaciones:** solo se guarda el hash SHA-256. La invitación va en el cuerpo de la solicitud, nunca en
  una URL, así que ningún log de acceso la registra, y la API nunca la escribe en el log.
- **Base de datos:** cada valor pasa por un parámetro, nunca por el texto del SQL; `DATABASE_URL` (con
  su contraseña) nunca se registra en los logs ni se repite en un error.
- **CI:** cada action de GitHub está fijada a un SHA de commit, y cada imagen, a un tag y un digest.
- **Servidor MCP:** por stdio o como un servicio sin token propio, ninguna contraseña ni invitación pasa por él, y un cambio que decide
  quién puede entrar le pregunta antes a una persona; consulta sus
  [notas de seguridad](#notas-de-seguridad).

Lo que corresponde al borde (ingress, gateway o proxy inverso), no a la app:

- **TLS y HSTS.** La app sirve HTTP sin cifrar.
- **Limitación de solicitudes** (rate limiting), sobre todo en `/auth/token` y `/auth/refresh`.
  Después de `MAX_LOGIN_ATTEMPTS` contraseñas incorrectas, un usuario queda bloqueado hasta que un
  admin llame a `/unblock`, así que un límite por IP ahí también evita que un atacante bloquee
  cuentas en masa. El último admin que puede iniciar sesión nunca queda bloqueado, así que en esa
  cuenta el límite también es lo que frena a quien intenta adivinar la contraseña: revisa si aparece
  `Last usable admin not blocked` en el log. El bloqueo impide el inicio de sesión, no los intentos: a
  la contraseña correcta de un usuario bloqueado, la API responde que está bloqueado. Por eso, después
  de un ataque, dale una contraseña nueva antes de desbloquearlo.
- **Conexiones simultáneas.** Un cuerpo de más de 16 KB se rechaza (413), pero miles de cuerpos pequeños
  a la vez todavía ocupan memoria, sin iniciar sesión: con 256 MB, la API en Go soportó 1.000 de 16 KB, y
  no soportó 3.000. Limita las solicitudes por IP. Los encabezados de más de unos 16 KB también se
  rechazan, antes de que la API vea la solicitud.
- **Clientes lentos.** La API en Python espera para siempre una solicitud que nunca termina, así que es el
  proxy quien debe abandonarla, como hace nginx después de 60 segundos.

Los 26 usuarios ficticios tienen contraseñas públicas: nunca ejecutes `uv run seed` en un deployment
público.

---

## QA

![Reporte de QA v3.0.0](docs/qa-v3.0.0.png)

El reporte de v3.0.0 viene de la suite de Playwright en `qa/` (consulta [Calidad del código](#qa)), ejecutada contra una instancia en vivo, y cubre escenarios de éxito y de falla:

- **Login**: formulario OAuth2, contraseña incorrecta y email desconocido con la misma respuesta, cuerpo JSON rechazado, el `/login` de la v1 ya no existe
- **Tokens**: rotación del refresh, reutilización de un refresh token ya usado que revoca todas las sesiones, logout, y bearer tokens ausentes, mal formados, alterados o de tipo incorrecto
- **Roles**: un usuario recibe 403 en cada ruta de admin, incluso con su propio ID; sin registro público
- **Perfil propio**: `/users/me`, se ignora un rol enviado ahí, cambio de contraseña con la contraseña actual, sesiones anteriores revocadas
- **Estado del usuario**: la inactivación corta el acceso de inmediato, incluso para un token emitido antes; reactivación, bloqueo después de 5 fallas, desbloqueo
- **Último admin**: no se puede inactivar, eliminar ni degradar
- **Swagger UI**: el botón **Authorize** inicia sesión y después las rutas protegidas funcionan en el navegador

Los reportes de [v1.0.0](docs/qa-v1.0.0.png) y [v2.0.0](docs/qa-v2.0.0.png) se conservan como referencia.

---

## Apoyo

El proyecto es gratuito y de código abierto. Si te ayudó, puedes apoyarlo en GitHub:
[♥ Patrocinar en GitHub](https://github.com/sponsors/nielsencampos)

---

## Licencia

MIT, consulta [LICENSE](LICENSE).

---

Hecho con [Claude Code](https://claude.ai/code), de [Anthropic](https://anthropic.com).
