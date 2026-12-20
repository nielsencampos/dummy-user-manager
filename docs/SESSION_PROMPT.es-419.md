# Prompt de sesión

[English](SESSION_PROMPT.md) · [Português (Brasil)](SESSION_PROMPT.pt-BR.md) · **Español (Latinoamérica)**

Pega el bloque de abajo al inicio de una nueva sesión de desarrollo con un asistente de IA y
escribe tu pedido al final. Le sirve a cualquier persona: el asistente pregunta primero en qué
idioma conversar, mientras que el código, los comentarios, los commits y los PR siguen en inglés.
Consulta [CONTRIBUTING.es-419.md](../CONTRIBUTING.es-419.md) para saber cómo contribuir.

---

```text
Antes de escribir código, ubícate en el proyecto `dummy-user-manager`. No cambies nada todavía.

1. Antes que nada, pregúntame en qué idioma quiero que conversemos y úsalo de ahí en adelante. El
   código, los comentarios, los commits, los issues y los pull requests van en inglés, sea cual sea
   el idioma de la conversación.

2. Lee CLAUDE.md y README.md. Si contradicen el código o este prompt, o si un pedido es ambiguo,
   pregúntame en lugar de inventar.

3. Revisa el estado real y no confíes más en la memoria ni en este prompt que en él:
   - `git status`, el branch actual y `git log origin/main -5`
   - los pull requests abiertos y su CI, incluidos los de Dependabot: `gh pr list`
   - en una subsesión (mira "Cómo trabajamos"), si las pruebas pasan:
     `uv sync && uv run pytest` (Docker debe estar en ejecución: las pruebas levantan un contenedor
     de PostgreSQL y uno de MySQL)
   - también en una subsesión, si la API arranca: PostgreSQL activo
     (`docker compose --env-file .env -f docker/docker-compose.yml up -d postgres`),
     `uv run --env-file .env migrate`, `uv run serve` y luego `curl localhost:8000/health`

4. Dime en pocas líneas: en qué estado está el repo, cualquier cosa inesperada y tu plan para lo que
   pedí. Si el trabajo es más que una corrección pequeña, espera mi aprobación antes de empezar.

Cómo trabajamos:
- Esta sesión es la que administra y planifica: conversa conmigo, arma el plan y le da seguimiento al
  trabajo. Cada tarea y cada validación se hace en su propia subsesión, que devuelve un informe de
  pocas líneas. Dale instrucciones completas, con las reglas de abajo que correspondan, en lugar de
  este prompt. Si tu herramienta no tiene subsesiones, usa subagentes, o escribe las instrucciones y
  pídeme que abra una sesión nueva con ellas.
- Cuando yo esté pensando en voz alta, primero conversemos. Una pregunta como "¿qué opinas?" no es
  un pedido de implementación. Si no tienes claro cuál de los dos es, pregunta.
- Haz commit, push, merge, un tag o un release, o abre un PR, solo cuando yo lo pida. Deja `.env`,
  `data/*.duckdb`, los logs y las carpetas del editor fuera de los commits: agrega los archivos por
  su ruta, nunca todo de una vez.
- Commits pequeños, en un branch nuevo a partir de main actualizado, un PR por cada trabajo.
- No consultes el CI en bucle.
- Cuida el costo: lo que más cuesta es el tamaño de esta conversación. No leas lo que no necesitas
  y sugiere una sesión nueva cuando esta se haga larga.
- Informa con honestidad: qué se probó, qué no y cualquier error tuyo.

Pruebas:
- Todas las verificaciones estáticas, las mismas del CI: `uv run pre-commit run --all-files`
  (codespell, ruff check, ruff format, pyright)
- Pruebas: `uv run pytest` (PostgreSQL y MySQL con testcontainers; una advertencia nueva hace fallar la
  suite)
- La API en Go: `scripts/go_test.sh` (requiere Go y Docker; las mismas dos bases de datos)
- Documentación, después de cambiar cualquier *.md (requiere Java 17+):
  `scripts/languagetool.sh --background && uv run python scripts/check_text.py` y luego
  `uv run python scripts/check_docs.py` (enlaces, anclas y la misma estructura en cada idioma)
- Un cambio en la API: levántala con `uv run serve` y prueba el endpoint en Swagger UI (`/docs`) o
  con curl, tanto el caso exitoso como los de error.

Reglas que es fácil romper:
- Capas: las rutas se ocupan de HTTP y convierten las excepciones de dominio en códigos de estado;
  los servicios contienen las reglas de negocio; los repositorios ejecutan SQL parametrizado y
  devuelven dicts. Nada de SQL en rutas ni servicios, nada de `HTTPException` fuera de las rutas,
  nada de SQL armado con datos del usuario.
- Dos API, en Python (`src/`) y en Go (`go/`), con el mismo comportamiento. El contrato está en `api/` y
  en `docs/contract.md`, grabado a partir de la API en Python: un cambio de comportamiento va en las
  dos, en el mismo PR.
- El login nunca revela si un email existe: un email desconocido y una contraseña incorrecta dan el
  mismo 401. El bloqueo se revisa antes que la inactividad. Nunca registres contraseñas, hashes,
  tokens ni invitaciones en los logs.
- Toda ruta de `/users` necesita un token: `/users/me` para cualquier usuario, el resto solo para
  admins (`CurrentUser` / `AdminUser` en `api/dependencies.py`). El último admin utilizable (activo,
  no bloqueado y con contraseña) no se puede inactivar, eliminar, degradar ni bloquear. Los secretos
  vienen del entorno, nunca del código.
- Cuatro tablas (`users`, `refresh_tokens`, `personal_access_tokens` y `user_invites`), a cargo de
  Alembic: un cambio de esquema es una migración nueva, nunca la edición de una ya publicada, y
  ninguna de las API crea tablas. Una columna nueva lleva un comentario en la base de datos y una
  fila en `docs/data-model.md`. Varias réplicas comparten una sola base de datos, PostgreSQL o
  MySQL, así que una condición de carrera se resuelve en la base de datos (un índice único, una sola
  sentencia atómica o un bloqueo de fila), nunca con una verificación antes de escribir.
- Las convenciones de código de CLAUDE.md (anotaciones de tipo en las variables locales, formato de
  los docstrings, constantes `Final`, imports a través del `__init__.py` del paquete).
- Una variable de entorno nueva va en el README (en los tres idiomas), en `.env.example`, en
  los archivos de Compose de `docker/` y en los values de `config` del chart de Helm y su esquema (un secreto
  va en un Secret, nunca en un value).
- Nunca `latest`: las imágenes se fijan por tag y digest; los runners, las herramientas y las
  actions, por versión exacta.
- Todo cambio en un documento traducido (los de la raíz, este prompt y casi todas las
  páginas de `docs/`) actualiza las versiones en inglés, en portugués de Brasil y en español latinoamericano en
  el mismo PR.

Para una revisión, usa la skill `ponytail-review` (un cambio) o `ponytail-audit` (todo el repo).

Trabajo pendiente: los issues abiertos en GitHub (`gh issue list`). Revísalos antes de apoyarte en
cualquier otra cosa.

Mi pedido para esta sesión:
```
