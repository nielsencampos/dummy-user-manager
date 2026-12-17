# Cómo contribuir

[English](CONTRIBUTING.md) · [Português (Brasil)](CONTRIBUTING.pt-BR.md) · **Español (Latinoamérica)**

¡Gracias por tu interés en contribuir a este proyecto!

## Primeros pasos

1. Haz un fork del repositorio
2. Clona tu fork:
   ```bash
   git clone https://github.com/<tu-usuario>/dummy-user-manager.git
   cd dummy-user-manager
   ```
3. Instala [uv](https://docs.astral.sh/uv/) y sincroniza las dependencias:
   ```bash
   uv sync
   ```
4. Instala los hooks de pre-commit, una sola vez:
   ```bash
   uv run pre-commit install
   ```
5. Levanta PostgreSQL y la API, con 26 usuarios ficticios si quieres:
   ```bash
   cp .env.example .env   # define JWT_SECRET_KEY y POSTGRES_PASSWORD
   docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
   uv run --env-file .env migrate
   uv run --env-file .env seed   # opcional
   uv run serve
   ```
   Consulta el [README](README.es-419.md) para Docker, Kubernetes y las opciones, y la [referencia de la API](docs/api-reference.es-419.md).

## Trabajar con un asistente de IA

Si usas un asistente de IA para programar (Claude Code u otro), pega el bloque de
[docs/SESSION_PROMPT.es-419.md](docs/SESSION_PROMPT.es-419.md) al inicio de cada sesión. El
asistente pregunta en qué idioma quieres conversar, revisa el estado real del repo y tiene a mano
las reglas que es fácil romper. [CLAUDE.md](CLAUDE.md) contiene las reglas del proyecto que sigue
el asistente. Para una revisión, las skills `ponytail-review` y `ponytail-audit`, en
`.claude/skills/`, están adaptadas a este servicio.

## Hacer cambios

- Crea un branch a partir de `main` para tu cambio; cada commit debe contener un solo cambio
  lógico.
- **Hay dos API, en Python y en Go, y dan las mismas respuestas.** Un cambio de comportamiento va en las dos y en el
  contrato, en el mismo pull request. Los pasos están en "The contract", en [CLAUDE.md](CLAUDE.md#the-contract). Si solo conoces uno de los dos lenguajes, dilo: podemos
  hacer juntos la otra parte.
- Mantén separadas las capas, en las dos: las rutas se ocupan de HTTP y de los
  códigos de estado, los servicios contienen las reglas de negocio y los repositorios ejecutan las
  consultas SQL. [CLAUDE.md](CLAUDE.md) enumera las convenciones de código.
- Ejecuta las verificaciones antes de abrir un pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest

  # si cambiaste la API en Go
  scripts/go_test.sh
  (cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
  ```
  Los hooks de pre-commit ejecutan codespell (ortografía en inglés), Ruff (lint y formato), Pyright
  y verificaciones básicas de los archivos en cada commit. El CI ejecuta las mismas verificaciones.
- Las pruebas corren sobre un PostgreSQL y un MySQL desechables que levanta testcontainers (Docker debe
  estar en ejecución; `--engine postgresql` basta mientras trabajas). Agrega o actualiza pruebas para cualquier cambio en una regla, en el SQL o en quién puede llamar a una ruta. Un cambio en el esquema de la base de datos es una migración nueva de
  Alembic (`uv run --env-file .env alembic revision -m "..."`), nunca la edición de una ya publicada.
- Antes de un release, ejecuta la suite de QA de Playwright contra la API en vivo
  (`uv run pytest qa`; consulta [Calidad](docs/quality.es-419.md#qa), que tiene todas las verificaciones).
- Ninguna base de datos entra al repositorio. En tu máquina, levanta PostgreSQL con Docker Compose,
  luego ejecuta `uv run --env-file .env migrate` y, si quieres datos ficticios,
  `uv run --env-file .env seed`.
- La documentación está en tres idiomas: inglés, portugués de Brasil (`.pt-BR.md`) y español latinoamericano (`.es-419.md`). Eso vale para cada documento de la raíz y
  cada página de `docs/`, salvo las pocas que solo existen en inglés. Cambia las tres versiones en el mismo pull request. Si no hablas uno de ellos, dilo.
- Si creas, renombras o borras un archivo, cambia su frase en `scripts/tree.toml`, en los tres idiomas, y escribe otra vez el
  [mapa del proyecto](docs/tree.es-419.md): `git add` del archivo, después `uv run python scripts/project_tree.py`.
- Si cambias cualquier documento, revisa el texto con LanguageTool en los tres idiomas (requiere
  Java 17+; el script descarga LanguageTool una sola vez en `.cache/`), y los enlaces, las anclas y
  la estructura de las traducciones con `check_docs.py`:
  ```bash
  scripts/languagetool.sh --background && uv run python scripts/check_text.py
  uv run python scripts/check_docs.py
  ```
  El CI también ejecuta las dos verificaciones. Si LanguageTool señala algo que no es un error real, como el nombre
  de un producto, permítelo en `scripts/text_check.toml` con un comentario.

## Enviar un pull request

1. Haz push de tu branch y abre un pull request hacia `main`.
2. Completa la plantilla del pull request: qué cambió, por qué y cómo lo probaste.
3. El CI (lint, formato, ortografía, verificación de tipos, pruebas y las verificaciones de la
   documentación) debe pasar antes del merge.

## Reportar bugs o sugerir funcionalidades

Usa las plantillas de issues (Bug report o Feature request) al abrir un issue. Una falla de
seguridad nunca va en un issue, que todos pueden leer: [SECURITY.es-419.md](SECURITY.es-419.md) muestra cómo enviarla en privado.

## Lo que queda afuera

Antes de que gastes tu tiempo, estas son las ideas que rechazaríamos, por bueno que sea el código:

- frontend, envío de emails y registro público: solo un admin crea usuarios
- microservicios, o más tablas de las que piden usuarios, tokens e invitaciones
- un ORM para las consultas
- MariaDB, o cualquier otra base de datos
- réplicas, failover o respaldos de la base de datos en el chart, o el chart de base de datos de otra persona: para eso existe el modo externo
- una lista de access tokens revocados: viven 15 minutos
- una ruta para bloquear a un usuario a mano: solo las contraseñas incorrectas bloquean, e inactivar ya corta el acceso

Las [decisiones](docs/adr/README.es-419.md) dicen por qué. Si crees que una de ellas está mal, abre un issue antes del código.

## ¿Crees que exageramos? Se puede empeorar.

Este proyecto ya tiene dos API, dos bases de datos y un pato con corbata. Si sabes cómo hacerlo todavía más **OverKill**, abre un [issue](../../issues) o manda un pull request: la próxima versión puede llevar tu firma.

Y no hace falta nada grandioso. Corregir una coma, señalar una frase confusa o hacer una pregunta también es contribuir. Si la idea es grande, empieza por un issue, y conversamos antes de que
gastes tu fin de semana.

*Lo único que no vale es un deploy el viernes por la noche.* 🦆
