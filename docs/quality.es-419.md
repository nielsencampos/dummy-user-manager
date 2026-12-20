# Calidad

[English](quality.md) · [Português (Brasil)](quality.pt-BR.md) · **Español (Latinoamérica)**

Cómo se verifica el proyecto, y cómo ejecutar cada verificación en tu máquina. El CI ejecuta todo esto en cada cambio, menos la verificación de las políticas de red:
[CI/CD](xok.es-419.md#cicd) muestra el camino, paso a paso. Docker debe estar en ejecución para las pruebas y para el QA.

## Los comandos

```bash
# Python
uv run pytest                 # las pruebas, en PostgreSQL y en MySQL
uv run pytest --cov           # con cobertura de ramas por archivo (falla por debajo del 97%)
uv run ruff check .           # errores comunes
uv run ruff format --check .  # formato
uv run pyright                # tipos
uv run codespell              # ortografía en inglés

# Go (necesita Go, y uv para las tablas)
scripts/go_test.sh            # las pruebas, en las dos bases de datos, con cobertura (falla por debajo del 95%)
(cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
```

El chart de Helm también tiene sus pruebas, `uv run pytest tests/test_chart.py`, que necesitan Helm y ningún clúster. Las políticas de red se prueban en uno real:
consulta [Verificación de las políticas de red](infrastructure.es-419.md#verificación-de-las-políticas-de-red).

## Las pruebas

Usan un PostgreSQL y un MySQL reales, nunca uno de mentira. [testcontainers](https://testcontainers.com/) inicia los dos una vez por ejecución, con imágenes fijadas, y los borra al
final. `--engine postgresql` o `--engine mysql` ejecuta las pruebas en uno solo de los dos. El CI da los suyos, en `TEST_DATABASE_URL` y `TEST_MYSQL_DATABASE_URL`.

Qué miran:

- **El contrato.** Más de 1.400 solicitudes con sus respuestas exactas. Las dos API tienen que dar las mismas.
- **Las reglas:** contraseñas, bloqueo, roles, tokens, invitaciones y el último admin. Y todas las rutas, para cada rol y cada tipo de token.
- **Dos solicitudes a la vez:** el mismo refresh token dos veces, un login durante un cambio de contraseña, dos admins que se quitan en el mismo instante. Cada una de estas pruebas falla si se quita su bloqueo.
- **La base de datos:** cada migración de ida y de vuelta, la copia de una base de datos a la otra, deadlocks, y un servidor que deja de responder.
- **Valores al azar.** [Hypothesis](https://hypothesis.readthedocs.io/) inventa nombres, correos y contraseñas, para encontrar los que nadie imaginó.
- **Lo que rodea al código:** los comandos, lo que Compose y el chart hacen con cada opción, y las versiones escritas en más de un lugar.

`uv run pytest tests/test_mcp_server.py tests/test_mcp_write_tools.py tests/test_mcp_http.py --api go` ejecuta las pruebas del servidor MCP en la API en Go.

## QA

Un robot, hecho con [Playwright](https://playwright.dev/python/), usa la API como lo haría una persona. Inicia una base de datos nueva y la API, con una clave y un admin
al azar, recorre todo y escribe un informe. Está en `qa/`, y `uv run pytest` solo no lo ejecuta.

```bash
uv run playwright install chromium   # una vez; sin él, la suite usa el Google Chrome instalado
uv run pytest qa                                     # Python en PostgreSQL, informe en qa/output/
uv run pytest qa --engine mysql                      # lo mismo en MySQL
uv run pytest qa --api go                            # lo mismo en la API en Go (necesita Go)
uv run pytest qa --tls                               # con la base de datos por TLS, verificado
uv run pytest qa --api both                          # las dos API a la vez, en una sola base de datos
uv run pytest qa --image dummy-user-manager:local    # en las imágenes; la de Go y la de MCP tienen el mismo tag
uv run pytest qa --qa-report docs/qa/qa-vX.Y.Z.png   # la imagen para un release
```

El CI lo ejecuta para cada API en cada base de datos, con y sin TLS, y una vez más en las imágenes. Para `--image`, construye antes las tres: los comandos están al comienzo de `docker/Dockerfile` y de
`docker/go.Dockerfile`. La página `/docs` carga sus scripts de internet, así que esa parte la necesita.

Por dónde pasa:

- **Login:** una contraseña incorrecta y un correo desconocido reciben la misma respuesta
- **Tokens:** la renovación, un refresh token ya gastado que termina todas las sesiones, uno terminado por un logout o una contraseña nueva que no termina ninguna otra, y tokens ausentes, alterados o de otro tipo
- **Roles:** un usuario recibe un 403 en cada ruta de admin
- **Perfil propio:** se ignora un rol enviado ahí, y una contraseña nueva termina las sesiones anteriores
- **Tokens personales e invitaciones:** lo que puede cada uno, y lo que no
- **Estado:** una inactivación corta el acceso al instante, incluso de un token anterior; cinco contraseñas incorrectas bloquean; al último admin no se lo puede quitar ni bloquear
- **La página `/docs`:** el botón **Authorize** inicia sesión, en un navegador real

Este es el informe de la 4.0.1, con la API en Python y PostgreSQL. Las otras combinaciones pasan por lo mismo. Los de la [1.0.0](qa/qa-v1.0.0.png), la [2.0.0](qa/qa-v2.0.0.png), la [3.0.0](qa/qa-v3.0.0.png) y la [4.0.0](qa/qa-v4.0.0.png) también están aquí.

![Informe de QA de la versión 4.0.1](qa/qa-v4.0.1.png)

## La documentación

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
uv run python scripts/project_tree.py --check
```

- [LanguageTool](https://languagetool.org/) lee la gramática y la ortografía en los tres idiomas. Necesita Java 17 o posterior, y el script lo descarga una vez en `.cache/`.
- `check_docs.py` busca enlaces rotos, y traducciones cuyos títulos, tablas o bloques de código no son los de la página en inglés.
- `project_tree.py` falla cuando falta un archivo en el [mapa del proyecto](tree.es-419.md).

### El sitio

El sitio muestra estos mismos textos. Para armarlo necesitas el Node de `site/package.json`:

```bash
npm ci --prefix site
npm run build --prefix site
uv run python scripts/check_site.py   # cada enlace, y cada diagrama en un navegador real
npm run dev --prefix site             # o míralo mientras escribes (ejecútalo otra vez para ver un cambio)
```

## Antes de cada commit

```bash
uv run pre-commit install           # una vez: desde entonces se ejecuta solo
uv run pre-commit run --all-files   # o cuando quieras
```

Ejecuta codespell, ruff, pyright y algunas verificaciones de los archivos, en las mismas versiones que el CI.
