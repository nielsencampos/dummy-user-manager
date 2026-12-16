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
   Consulta el [README](README.es-419.md) para Docker, Kubernetes y la referencia completa de la API.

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
- Mantén separadas las capas: las rutas se ocupan de HTTP y convierten las excepciones de dominio en
  códigos de estado, los servicios contienen las reglas de negocio y los repositorios ejecutan las
  consultas SQL. [CLAUDE.md](CLAUDE.md) enumera las convenciones de código.
- Ejecuta las verificaciones antes de abrir un pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest
  ```
  Los hooks de pre-commit ejecutan codespell (ortografía en inglés), Ruff (lint y formato), Pyright
  y verificaciones básicas de los archivos en cada commit. El CI ejecuta las mismas verificaciones.
- Las pruebas corren sobre un PostgreSQL y un MySQL desechables que levanta testcontainers (Docker debe
  estar en ejecución; `--engine postgresql` basta mientras trabajas). Agrega o actualiza pruebas en `tests/` para cualquier cambio en los esquemas, el
  servicio o el repositorio. Un cambio en el esquema de la base de datos es una migración nueva de
  Alembic (`uv run --env-file .env alembic revision -m "..."`), nunca la edición de una ya publicada.
- Antes de un release, ejecuta la suite de QA de Playwright contra la API en vivo
  (`uv run pytest qa`; consulta la sección de QA del README).
- Ninguna base de datos entra al repositorio. En tu máquina, levanta PostgreSQL con Docker Compose,
  luego ejecuta `uv run --env-file .env migrate` y, si quieres datos ficticios,
  `uv run --env-file .env seed`.
- La documentación es trilingüe: `README.md` en inglés, `README.pt-BR.md` en portugués de Brasil y
  `README.es-419.md` en español latinoamericano, y lo mismo vale para CONTRIBUTING,
  CODE_OF_CONDUCT, SECURITY y el prompt de sesión. Cambia las tres versiones en el mismo pull
  request.
- Si creas, renombras o borras un archivo, cambia su frase en `scripts/tree.toml`, en los tres idiomas, y escribe otra vez el
  [mapa del proyecto](docs/tree.es-419.md): `git add` del archivo, después `uv run python scripts/project_tree.py`.
- Si cambias cualquier documento, revisa el texto con LanguageTool en los tres idiomas (requiere
  Java 17+; el script descarga LanguageTool una sola vez en `.cache/`), y los enlaces, las anclas y
  la estructura de las traducciones con `check_docs.py`:
  ```bash
  scripts/languagetool.sh --background && uv run python scripts/check_text.py
  uv run python scripts/check_docs.py
  ```
  El CI también ejecuta ambas. Si LanguageTool señala algo que no es un error real, como el nombre
  de un producto, permítelo en `scripts/text_check.toml` con un comentario.

## Enviar un pull request

1. Haz push de tu branch y abre un pull request hacia `main`.
2. Completa la plantilla del pull request: qué cambió, por qué y cómo lo probaste.
3. El CI (lint, formato, ortografía, verificación de tipos, pruebas y las verificaciones de la
   documentación) debe pasar antes del merge.

## Reportar bugs o sugerir funcionalidades

Usa las plantillas de issues (Bug report o Feature request) al abrir un issue. Para problemas de
seguridad, sigue [SECURITY.es-419.md](SECURITY.es-419.md) en lugar de abrir un issue público.
