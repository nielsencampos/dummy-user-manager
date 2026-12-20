<!-- Written by scripts/project_tree.py from scripts/tree.toml. Do not edit it. -->

# El mapa del proyecto

[English](tree.md) · [Português (Brasil)](tree.pt-BR.md) · **Español (Latinoamérica)**

Para qué sirve cada carpeta y cada archivo. Primero un camino corto, para ver las capas en acción. Después el mapa entero, con carpetas que se abren con un clic.

Para entender cómo encajan las partes, lee la [arquitectura](architecture.es-419.md).

## Sigue un login

La mejor manera de entrar al código es seguir una solicitud desde la puerta hasta la base de datos. Esta es `POST /auth/token`, con un correo y una contraseña. Elige
una columna, Python o Go, y lee las funciones en orden. Después mira la otra columna: los pasos son los mismos.

| | Qué pasa | Python | Go |
|---|---|---|---|
| 1 | La ruta recibe el formulario. Conoce HTTP, y ninguna regla | [`auth.py`](../src/dummy_user_manager/api/routes/auth.py)<br>`login` | [`auth.go`](../go/internal/api/auth.go)<br>`login` |
| 2 | El service de autenticación une a otros dos: usuarios y tokens | [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py)<br>`login` | [`auth.go`](../go/internal/service/auth.go)<br>`Login` |
| 3 | Las reglas: comparar la contraseña, contar un fallo, rechazar a un usuario bloqueado | [`user_service.py`](../src/dummy_user_manager/services/user_service.py)<br>`login` | [`users.go`](../go/internal/service/users.go)<br>`Login` |
| 4 | Se lee al usuario por su correo. Aquí está el SQL | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`get_by_email` | [`users.go`](../go/internal/repository/users.go)<br>`GetByEmail` |
| 5 | Con la contraseña correcta, empieza una transacción. Puede ejecutarse otra vez después de un deadlock | [`database.py`](../src/dummy_user_manager/db/database.py)<br>`run` | [`database.go`](../go/internal/repository/database.go)<br>`Run` |
| 6 | La fila del usuario se bloquea, y se lee otra vez | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`lock` | [`users.go`](../go/internal/repository/users.go)<br>`Lock` |
| 7 | Se crean los tokens | [`token_service.py`](../src/dummy_user_manager/services/token_service.py)<br>`start_session` | [`tokens.go`](../go/internal/service/tokens.go)<br>`StartSession` |
| 8 | Se guarda el hash del refresh token, y la transacción termina | [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py)<br>`create` | [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go)<br>`Create` |
| 9 | Debajo de todo, lo que cambia entre PostgreSQL y MySQL | [`base.py`](../src/dummy_user_manager/db/engines/base.py)<br>`Engine` | [`engine.go`](../go/internal/repository/engine.go)<br>`engine` |

Mira otra vez el paso 6: al usuario ya se lo leyó en el paso 4, ¿por qué leerlo de nuevo? Porque, entre los dos, alguien pudo cambiar la contraseña. La
[arquitectura](architecture.es-419.md#un-login) cuenta el resto, con un dibujo, y hay una prueba que falla sin ese bloqueo, en
[Python](../tests/test_concurrency.py) y en [Go](../go/internal/service/races_test.go).

## El mapa entero

Haz clic en una carpeta para abrirla. Un documento en tres idiomas aparece una vez, y el enlace lleva al tuyo.

- [`.dockerignore`](../.dockerignore): Lo que queda fuera de las imágenes Docker.
- [`.env.example`](../.env.example): Todas las configuraciones, con un comentario. Cópialo a `.env` y complétalo.
- [`.gitattributes`](../.gitattributes): Le dice a git y a GitHub cómo tratar algunos archivos.
- [`.gitignore`](../.gitignore): Lo que nunca entra al repositorio, como `.env`.
- [`.pre-commit-config.yaml`](../.pre-commit-config.yaml): Las verificaciones que se ejecutan en tu máquina antes de cada commit.
- [`.python-version`](../.python-version): La versión de Python para desarrollar.
- [`CLAUDE.md`](../CLAUDE.md): Las reglas del proyecto, para asistentes y para personas. Solo en inglés.
- [`CODE_OF_CONDUCT.es-419.md`](../CODE_OF_CONDUCT.es-419.md): Cómo nos tratamos aquí.
- [`CONTRIBUTING.es-419.md`](../CONTRIBUTING.es-419.md): Cómo cambiar algo y enviarlo.
- [`LICENSE`](../LICENSE): MIT: úsalo, cámbialo, compártelo.
- [`README.es-419.md`](../README.es-419.md): La puerta de entrada: qué es, cómo instalarlo y configurarlo, y dónde leer el resto.
- [`SECURITY.es-419.md`](../SECURITY.es-419.md): Cómo informar una vulnerabilidad en privado.
- [`alembic.ini`](../alembic.ini): Solo para crear una migración nueva desde la línea de comandos.
- [`pyproject.toml`](../pyproject.toml): El paquete de Python: versión, dependencias, comandos, y la configuración de sus herramientas.
- [`uv.lock`](../uv.lock): La versión exacta de cada dependencia de Python. Lo escribe uv, nunca a mano.

<details>
<summary><b>.claude/</b>: Instrucciones para el asistente de IA que trabaja en el código.</summary>
<blockquote>


<details>
<summary><b>skills/</b>: Recetas que el asistente sigue cuando alguien las pide por su nombre.</summary>
<blockquote>


<details>
<summary><b>ponytail-audit/</b>: Una revisión de todo el repositorio.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-audit/SKILL.md): Qué buscar en todo el repositorio. Solo informa, no cambia nada.

</blockquote>
</details>

<details>
<summary><b>ponytail-review/</b>: Una revisión de un cambio.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-review/SKILL.md): Qué buscar en un cambio. Solo informa, no cambia nada.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>.github/</b>: Lo que lee GitHub: la automatización y los formularios.</summary>
<blockquote>

- [`FUNDING.yml`](../.github/FUNDING.yml): El botón para apoyar el proyecto.
- [`dependabot.yml`](../.github/dependabot.yml): Qué puede tocar el robot que propone actualizaciones, y cuándo.
- [`pull_request_template.md`](../.github/pull_request_template.md): El texto con que empieza un pull request nuevo.

<details>
<summary><b>ISSUE_TEMPLATE/</b>: Los formularios de un issue nuevo.</summary>
<blockquote>

- [`bug_report.md`](../.github/ISSUE_TEMPLATE/bug_report.md): El formulario para informar un bug.
- [`feature_request.md`](../.github/ISSUE_TEMPLATE/feature_request.md): El formulario para sugerir una idea.

</blockquote>
</details>

<details>
<summary><b>workflows/</b>: Lo que se ejecuta solo en GitHub.</summary>
<blockquote>

- [`ci.yml`](../.github/workflows/ci.yml): Las verificaciones de cada cambio, y la publicación de las imágenes, del chart y del sitio.
- [`netpol.yml`](../.github/workflows/netpol.yml): La verificación de las políticas de red en un clúster real. Se inicia a mano.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>api/</b>: No es una API: es el contrato que siguen las dos. Las rutas están en <code>src/dummy_user_manager/api/</code> y en <code>go/internal/api/</code>.</summary>
<blockquote>

- [`README.md`](../api/README.md): Qué hay en esta carpeta. Solo en inglés.
- [`openapi.yaml`](../api/openapi.yaml): Las rutas, qué recibe cada una y qué puede responder. Exportado del código Python.

<details>
<summary><b>cases/</b>: Más de 1.400 solicitudes y sus respuestas exactas. Las respuestas se graban, nunca se escriben a mano.</summary>
<blockquote>

- [`access.json`](../api/cases/access.json), [`bodies.json`](../api/cases/bodies.json), [`emails.json`](../api/cases/emails.json), [`http.json`](../api/cases/http.json), [`ids.json`](../api/cases/ids.json), [`json.json`](../api/cases/json.json), [`login.json`](../api/cases/login.json), [`names.json`](../api/cases/names.json), [`passwords.json`](../api/cases/passwords.json), [`query.json`](../api/cases/query.json), [`routes.json`](../api/cases/routes.json), [`values.json`](../api/cases/values.json): Las solicitudes de un tema, como dice su nombre, con sus respuestas.
- [`setup.json`](../api/cases/setup.json): El punto de partida de cada solicitud: usuarios, tokens y configuraciones, todo inventado.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>assets/</b>: Imágenes que muestra la documentación.</summary>
<blockquote>

- [`duck.svg`](../assets/duck.svg): Solo el pato, para el sitio.
- [`logo.png`](../assets/logo.png), [`logo.svg`](../assets/logo.svg): El pato con corbata.
- [`xok.png`](../assets/xok.png), [`xok.svg`](../assets/xok.svg): El mismo pato, alcanzado por un rayo: la insignia [XOK](xok.es-419.md).

</blockquote>
</details>

<details>
<summary><b>charts/</b>: La instalación en Kubernetes, con Helm. No hay otros manifiestos.</summary>
<blockquote>


<details>
<summary><b>dummy-user-manager/</b>: El chart de Helm: qué pregunta (<code>values.yaml</code>) y qué crea (<code>templates/</code>).</summary>
<blockquote>

- [`.helmignore`](../charts/dummy-user-manager/.helmignore): Lo que queda fuera del chart empaquetado.
- [`Chart.yaml`](../charts/dummy-user-manager/Chart.yaml): El nombre y la versión del chart.
- [`values.schema.json`](../charts/dummy-user-manager/values.schema.json): Rechaza un valor que no existe o es del tipo equivocado.
- [`values.yaml`](../charts/dummy-user-manager/values.yaml): Cada opción de una instalación, con su valor por defecto y un comentario. Nunca un secreto.

<details>
<summary><b>templates/</b>: Los objetos de Kubernetes. Cada uno lee los values, y ninguno tiene un secreto fijo.</summary>
<blockquote>

- [`NOTES.txt`](../charts/dummy-user-manager/templates/NOTES.txt): Lo que Helm muestra después de instalar: los próximos pasos.
- [`_helpers.tpl`](../charts/dummy-user-manager/templates/_helpers.tpl): Las piezas que comparten las otras plantillas, como nombres, labels y cómo describir una base de datos.
- [`checks.yaml`](../charts/dummy-user-manager/templates/checks.yaml): No crea nada: detiene una instalación cuyos values se contradicen.
- [`configmap.yaml`](../charts/dummy-user-manager/templates/configmap.yaml): Las configuraciones de la API que no son secretas.
- [`copy.yaml`](../charts/dummy-user-manager/templates/copy.yaml): El Job que lleva los datos a la otra base de datos, solo mientras lo pidas.
- [`deployment.yaml`](../charts/dummy-user-manager/templates/deployment.yaml): Los pods de la API, con las migraciones antes.
- [`mcp.yaml`](../charts/dummy-user-manager/templates/mcp.yaml): El servidor MCP como servicio, cuando está activo.
- [`mysql-secret.yaml`](../charts/dummy-user-manager/templates/mysql-secret.yaml): La contraseña de MySQL, generada una vez.
- [`mysql.yaml`](../charts/dummy-user-manager/templates/mysql.yaml): MySQL en el clúster: un pod y su volumen.
- [`networkpolicy.yaml`](../charts/dummy-user-manager/templates/networkpolicy.yaml): A qué puede llegar la API, y quién puede llegar a ella.
- [`pdb.yaml`](../charts/dummy-user-manager/templates/pdb.yaml): Mantiene un pod de la API en pie mientras se vacía una máquina.
- [`postgresql-secret.yaml`](../charts/dummy-user-manager/templates/postgresql-secret.yaml): La contraseña de PostgreSQL, generada una vez.
- [`postgresql.yaml`](../charts/dummy-user-manager/templates/postgresql.yaml): PostgreSQL en el clúster: un pod y su volumen.
- [`secret.yaml`](../charts/dummy-user-manager/templates/secret.yaml): La clave que firma los tokens, generada una vez si no traes la tuya.
- [`service.yaml`](../charts/dummy-user-manager/templates/service.yaml): La dirección de la API dentro del clúster.
- [`serviceaccount.yaml`](../charts/dummy-user-manager/templates/serviceaccount.yaml): Una cuenta para los pods, para clústeres que la piden.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docker/</b>: Las imágenes, y cómo ejecutar todo en una máquina con Compose.</summary>
<blockquote>

- [`Dockerfile`](../docker/Dockerfile): Las dos imágenes de Python: la API con las migraciones, y el servidor MCP.
- [`docker-compose.api-go.yml`](../docker/docker-compose.api-go.yml), [`docker-compose.api-python.yml`](../docker/docker-compose.api-python.yml): Lo que cambia con la API que eliges.
- [`docker-compose.base.yml`](../docker/docker-compose.base.yml): Lo que tiene cada combinación.
- [`docker-compose.db-external.yml`](../docker/docker-compose.db-external.yml), [`docker-compose.db-mysql.yml`](../docker/docker-compose.db-mysql.yml), [`docker-compose.db-postgresql.yml`](../docker/docker-compose.db-postgresql.yml): Lo que cambia con la base de datos que eliges.
- [`docker-compose.yml`](../docker/docker-compose.yml): El que inicias. Une a los otros, según lo que elige `.env`.
- [`go.Dockerfile`](../docker/go.Dockerfile): La imagen de la API en Go: el programa y nada más.

<details>
<summary><b>examples/</b>: Un <code>.env</code> listo para cada combinación, sin ningún secreto.</summary>
<blockquote>

- [`go-mysql.env`](../docker/examples/go-mysql.env), [`go-postgresql.env`](../docker/examples/go-postgresql.env), [`python-mysql.env`](../docker/examples/python-mysql.env), [`python-postgresql.env`](../docker/examples/python-postgresql.env): La combinación de su nombre. Cópialo a `.env` y completa las contraseñas.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docs/</b>: Lo que explica el proyecto. Cada texto en tres idiomas, con pocas excepciones.</summary>
<blockquote>

- [`SESSION_PROMPT.es-419.md`](../docs/SESSION_PROMPT.es-419.md): Qué pegar al empezar una sesión con un asistente de IA.
- [`api-reference.es-419.md`](../docs/api-reference.es-419.md): Todas las rutas de la API, con ejemplos, las reglas de validación y los errores.
- [`architecture.es-419.md`](../docs/architecture.es-419.md): Cómo encaja todo, por qué, y cuáles son sus límites.
- [`contract.md`](../docs/contract.md): Lo que las dos API deben hacer y una respuesta no muestra. Solo en inglés.
- [`data-model.es-419.md`](../docs/data-model.es-419.md): Todas las tablas y columnas de la base de datos, con su tipo, sus reglas y su razón.
- [`eks-rds.es-419.md`](../docs/eks-rds.es-419.md): Cómo instalar en Amazon EKS con la base de datos en RDS.
- [`infrastructure.es-419.md`](../docs/infrastructure.es-419.md): El clúster de prueba, la verificación de las reglas de red, cómo ajustarlas, y la configuración de GitHub en Terraform.
- [`mcp-server.es-419.md`](../docs/mcp-server.es-419.md): El servidor MCP: sus herramientas, su configuración, cómo ejecutarlo, y sus notas de seguridad.
- [`quality.es-419.md`](../docs/quality.es-419.md): Las pruebas, el QA y las otras verificaciones, y cómo ejecutar cada una.
- [`switch-database-kubernetes.es-419.md`](../docs/switch-database-kubernetes.es-419.md): Cómo pasar a la otra base de datos en un clúster.
- [`switch-database.es-419.md`](../docs/switch-database.es-419.md): Cómo pasar a la otra base de datos con Docker Compose, o a mano.
- [`template.es-419.md`](../docs/template.es-419.md): Qué cambiar en un repositorio creado a partir de esta plantilla.
- [`tree.es-419.md`](../docs/tree.es-419.md): Este mapa. Lo escribe `scripts/project_tree.py`.
- [`upgrading.es-419.md`](../docs/upgrading.es-419.md): Cómo actualizar desde 3.x y desde 2.x, con los datos, y cómo volver.
- [`xok.es-419.md`](../docs/xok.es-419.md): XGH, CI/CD y XOK, lo que basta para la mayoría de los proyectos, las historias y el manifiesto.

<details>
<summary><b>adr/</b>: Las decisiones que podrían haber sido otras, una por página: las opciones, la elección y su precio.</summary>
<blockquote>

- [`0001-two-apis-one-recorded-contract.es-419.md`](../docs/adr/0001-two-apis-one-recorded-contract.es-419.md), [`0002-one-sql-for-two-databases.es-419.md`](../docs/adr/0002-one-sql-for-two-databases.es-419.md), [`0003-one-owner-for-the-schema.es-419.md`](../docs/adr/0003-one-owner-for-the-schema.es-419.md), [`0004-races-are-settled-in-the-database.es-419.md`](../docs/adr/0004-races-are-settled-in-the-database.es-419.md), [`0005-the-last-admin-is-never-blocked.es-419.md`](../docs/adr/0005-the-last-admin-is-never-blocked.es-419.md), [`0006-short-access-tokens-and-stored-refresh-tokens.es-419.md`](../docs/adr/0006-short-access-tokens-and-stored-refresh-tokens.es-419.md), [`0007-a-program-never-holds-a-login.es-419.md`](../docs/adr/0007-a-program-never-holds-a-login.es-419.md), [`0008-mcp-server-is-a-client.es-419.md`](../docs/adr/0008-mcp-server-is-a-client.es-419.md), [`0009-go-with-the-standard-library.es-419.md`](../docs/adr/0009-go-with-the-standard-library.es-419.md), [`0010-the-breach-check-fails-open.es-419.md`](../docs/adr/0010-the-breach-check-fails-open.es-419.md), [`0011-changing-databases-stops-the-api.es-419.md`](../docs/adr/0011-changing-databases-stops-the-api.es-419.md), [`0012-one-database-pod-and-tested-policies.es-419.md`](../docs/adr/0012-one-database-pod-and-tested-policies.es-419.md), [`0013-nobody-bypasses-the-main-branch.es-419.md`](../docs/adr/0013-nobody-bypasses-the-main-branch.es-419.md), [`0014-a-site-that-reads-the-texts-where-they-are.es-419.md`](../docs/adr/0014-a-site-that-reads-the-texts-where-they-are.es-419.md): Una decisión cada uno, como dice su nombre.
- [`README.es-419.md`](../docs/adr/README.es-419.md): La lista de las decisiones.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: Lo que encontró el QA en cada versión, en una imagen.</summary>
<blockquote>

- [`qa-v1.0.0.png`](../docs/qa/qa-v1.0.0.png), [`qa-v2.0.0.png`](../docs/qa/qa-v2.0.0.png), [`qa-v3.0.0.png`](../docs/qa/qa-v3.0.0.png), [`qa-v4.0.0.png`](../docs/qa/qa-v4.0.0.png), [`qa-v4.0.1.png`](../docs/qa/qa-v4.0.1.png): El informe de QA de una versión pasada.

</blockquote>
</details>

<details>
<summary><b>releases/</b>: Qué cambió en cada versión.</summary>
<blockquote>

- [`v2.0.0.md`](../docs/releases/v2.0.0.md), [`v3.0.0.es-419.md`](../docs/releases/v3.0.0.es-419.md), [`v4.0.0.es-419.md`](../docs/releases/v4.0.0.es-419.md), [`v4.0.1.es-419.md`](../docs/releases/v4.0.1.es-419.md): Las notas de esa versión.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>go/</b>: La API en Go: las mismas respuestas, de otra cocina.</summary>
<blockquote>

- [`.golangci.yml`](../go/.golangci.yml): Las reglas del linter de Go.
- [`go.mod`](../go/go.mod): La versión de Go, y las dependencias.
- [`go.sum`](../go/go.sum): La huella de cada dependencia. La escribe Go, nunca a mano.

<details>
<summary><b>cmd/</b>: Los programas. Hay uno.</summary>
<blockquote>


<details>
<summary><b>api/</b>: El programa de la API. Solo lo que une las partes.</summary>
<blockquote>

- [`main.go`](../go/cmd/api/main.go): Empieza a leer aquí: configuración, base de datos, services, servidor, y una parada limpia.
- [`main_test.go`](../go/cmd/api/main_test.go): Arranca y detiene el programa entero.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>internal/</b>: Las capas, cada una en su carpeta. El nombre <code>internal</code> significa que ningún otro proyecto puede importarlas.</summary>
<blockquote>


<details>
<summary><b>api/</b>: La capa HTTP. Aquí no van reglas de negocio ni SQL.</summary>
<blockquote>

- [`api.go`](../go/internal/api/api.go): Las verificaciones por las que pasa cada solicitud, en orden, antes de su handler.
- [`api_test.go`](../go/internal/api/api_test.go), [`json_test.go`](../go/internal/api/json_test.go), [`multipart_test.go`](../go/internal/api/multipart_test.go), [`users_test.go`](../go/internal/api/users_test.go): Pruebas del archivo del mismo nombre.
- [`auth.go`](../go/internal/api/auth.go): Login, refresh y logout.
- [`body.go`](../go/internal/api/body.go): Lee el cuerpo, con su límite de tamaño, y el formulario del login.
- [`contract_test.go`](../go/internal/api/contract_test.go): Envía cada solicitud grabada y compara la respuesta entera.
- [`docs.go`](../go/internal/api/docs.go): Sirve el contrato y las páginas que lo muestran.
- [`first_admin.go`](../go/internal/api/first_admin.go): Crea el primer admin cuando arranca la API.
- [`health.go`](../go/internal/api/health.go): Las dos verificaciones de salud.
- [`invites.go`](../go/internal/api/invites.go): Las rutas de las invitaciones.
- [`json.go`](../go/internal/api/json.go): Un lector de JSON que da los mismos errores que el de Python. [Por qué](adr/0009-go-with-the-standard-library.es-419.md).
- [`middleware.go`](../go/internal/api/middleware.go): Lo que rodea a cada solicitud: encabezados, errores, y terminar lo que empezó.
- [`multipart.go`](../go/internal/api/multipart.go): El login en `multipart`, leído como lo lee `python-multipart` en la API en Python, cuerpos rotos incluidos.
- [`openapi.json`](../go/internal/api/openapi.json): Una copia del contrato, dentro del programa. La escribe un script.
- [`personal_tokens.go`](../go/internal/api/personal_tokens.go): Las rutas de los tokens personales.
- [`responses.go`](../go/internal/api/responses.go): Escribe las respuestas, y convierte los errores en ellas.
- [`router.go`](../go/internal/api/router.go): Encuentra la ruta de una solicitud, con el 404 y el 405 del contrato.
- [`routes.go`](../go/internal/api/routes.go): La tabla de rutas, y quién puede llamar a cada una.
- [`schemas.go`](../go/internal/api/schemas.go): Los campos que recibe cada ruta.
- [`users.go`](../go/internal/api/users.go): Las rutas de los usuarios.
- [`validation.go`](../go/internal/api/validation.go): Verifica cada campo, con los mensajes del contrato.

<details>
<summary><b>pages/</b>: Las páginas de <code>/docs</code> y <code>/redoc</code>. Copias, escritas por un script.</summary>
<blockquote>

- [`docs.html`](../go/internal/api/pages/docs.html), [`oauth2-redirect.html`](../go/internal/api/pages/oauth2-redirect.html), [`redoc.html`](../go/internal/api/pages/redoc.html): Las mismas páginas que sirve la API en Python.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>client/</b>: Llamadas a otros servicios.</summary>
<blockquote>

- [`pwned_passwords.go`](../go/internal/client/pwned_passwords.go): Le pregunta a Pwned Passwords si una contraseña se filtró, sin decirle cuál.
- [`pwned_passwords_test.go`](../go/internal/client/pwned_passwords_test.go): Pruebas de esa llamada, sin red.

</blockquote>
</details>

<details>
<summary><b>config/</b>: La configuración, leída una vez al arrancar. Nadie más lee el entorno.</summary>
<blockquote>

- [`config.go`](../go/internal/config/config.go): Cada configuración, su valor por defecto y su error.
- [`config_test.go`](../go/internal/config/config_test.go): Pruebas de la configuración.
- [`database.go`](../go/internal/config/database.go): Lee `DATABASE_URL`, que elige la base de datos.
- [`secret.go`](../go/internal/config/secret.go): Un texto que nunca se muestra en un log.

</blockquote>
</details>

<details>
<summary><b>dbtest/</b>: Solo para las pruebas.</summary>
<blockquote>

- [`dbtest.go`](../go/internal/dbtest/dbtest.go): Le da a cada prueba un PostgreSQL y un MySQL reales.

</blockquote>
</details>

<details>
<summary><b>repository/</b>: El único lugar con SQL. Ninguna regla sobre quién puede hacer qué.</summary>
<blockquote>

- [`database.go`](../go/internal/repository/database.go): Presta conexiones, y ejecuta otra vez una transacción después de un deadlock.
- [`database_test.go`](../go/internal/repository/database_test.go): Pruebas de las transacciones y de lo que cambia cada escritura.
- [`dial.go`](../go/internal/repository/dial.go), [`dial_linux.go`](../go/internal/repository/dial_linux.go), [`dial_other.go`](../go/internal/repository/dial_other.go): Abre la conexión de modo que un servidor que desapareció se note en segundos; una parte es solo para Linux.
- [`dial_linux_test.go`](../go/internal/repository/dial_linux_test.go), [`dial_test.go`](../go/internal/repository/dial_test.go): Pruebas de eso.
- [`engine.go`](../go/internal/repository/engine.go): La lista de lo que cambia entre las dos bases de datos.
- [`errors.go`](../go/internal/repository/errors.go): Errores de la base de datos, sin nada secreto en su texto.
- [`invites.go`](../go/internal/repository/invites.go): El SQL de las invitaciones.
- [`mysql.go`](../go/internal/repository/mysql.go): Lo que es solo de MySQL.
- [`personal_tokens.go`](../go/internal/repository/personal_tokens.go): El SQL de los tokens personales.
- [`postgresql.go`](../go/internal/repository/postgresql.go): Lo que es solo de PostgreSQL.
- [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go): El SQL de los refresh tokens.
- [`schema.go`](../go/internal/repository/schema.go): Rechaza una base de datos cuyas tablas faltan o son viejas.
- [`tls_test.go`](../go/internal/repository/tls_test.go): Pruebas del certificado de la base de datos: correcto, de otra CA, para otro nombre.
- [`users.go`](../go/internal/repository/users.go): El SQL de los usuarios, con los bloqueos.

</blockquote>
</details>

<details>
<summary><b>service/</b>: Las reglas de negocio. Aquí no van HTTP ni SQL.</summary>
<blockquote>

- [`auth.go`](../go/internal/service/auth.go): Login, refresh, logout, y quién está detrás de un token.
- [`changes_races_test.go`](../go/internal/service/changes_races_test.go): Lo mismo para el último admin, las contraseñas, las invitaciones y los tokens personales.
- [`crossover_test.go`](../go/internal/service/crossover_test.go): Lo que hace una API se usa en la otra: contraseñas, tokens e invitaciones.
- [`email.go`](../go/internal/service/email.go): Qué correos son válidos, y en qué forma se guardan.
- [`email_test.go`](../go/internal/service/email_test.go), [`invites_test.go`](../go/internal/service/invites_test.go), [`personal_tokens_test.go`](../go/internal/service/personal_tokens_test.go), [`tokens_test.go`](../go/internal/service/tokens_test.go), [`user_changes_test.go`](../go/internal/service/user_changes_test.go), [`users_test.go`](../go/internal/service/users_test.go): Pruebas del archivo del mismo nombre.
- [`errors.go`](../go/internal/service/errors.go): Lo que un service puede rechazar, y con qué palabras.
- [`ids.go`](../go/internal/service/ids.go): Lee un ID como lo lee Python.
- [`invites.go`](../go/internal/service/invites.go): Las reglas de las invitaciones.
- [`names.go`](../go/internal/service/names.go): Qué nombres son válidos.
- [`passwords.go`](../go/internal/service/passwords.go): Hace el hash de las contraseñas y las compara.
- [`personal_tokens.go`](../go/internal/service/personal_tokens.go): Las reglas de los tokens personales.
- [`races_test.go`](../go/internal/service/races_test.go): Dos solicitudes a la vez sobre un usuario: login y refresh. Cada prueba falla sin su bloqueo.
- [`service_test.go`](../go/internal/service/service_test.go): Lo que comparten las otras pruebas de esta carpeta, como un reloj que se mueve.
- [`tokens.go`](../go/internal/service/tokens.go): Firma access tokens, y cambia refresh tokens.
- [`user_changes.go`](../go/internal/service/user_changes.go): Lo que se hace con un usuario que ya existe.
- [`users.go`](../go/internal/service/users.go): La creación de un usuario, el login, el bloqueo y el último admin.

<details>
<summary><b>testdata/</b>: Lo que usan las pruebas de esta carpeta.</summary>
<blockquote>

- [`python_api.py`](../go/internal/service/testdata/python_api.py): El lado Python del intercambio entre las dos API.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>infra/</b>: La infraestructura como código, con Terraform.</summary>
<blockquote>


<details>
<summary><b>github/</b>: La configuración de este repositorio en GitHub. Solo quien mantiene el proyecto la aplica.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/github/.terraform.lock.hcl): La versión exacta de los providers.
- [`imports.tf`](../infra/github/imports.tf): Trae lo que ya existía, en vez de crearlo otra vez.
- [`main.tf`](../infra/github/main.tf): La configuración, las opciones de seguridad, dónde se publica el sitio y la protección del branch principal.
- [`outputs.tf`](../infra/github/outputs.tf): Lo que te dice al final.
- [`terraform.tfvars`](../infra/github/terraform.tfvars): Los valores: el nombre, la descripción y los topics.
- [`variables.tf`](../infra/github/variables.tf): Lo que puedes elegir.
- [`versions.tf`](../infra/github/versions.tf): Las versiones de Terraform y de los providers.

</blockquote>
</details>

<details>
<summary><b>local/</b>: Un clúster desechable en tu máquina, para probar el chart.</summary>
<blockquote>


<details>
<summary><b>app/</b>: Después el chart, instalado en él.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/app/.terraform.lock.hcl): La versión exacta de los providers.
- [`main.tf`](../infra/local/app/main.tf): El namespace, los secretos de prueba y la instalación.
- [`outputs.tf`](../infra/local/app/outputs.tf): Lo que te dice al final.
- [`variables.tf`](../infra/local/app/variables.tf): Lo que puedes elegir.
- [`versions.tf`](../infra/local/app/versions.tf): Las versiones de Terraform y de los providers.

</blockquote>
</details>

<details>
<summary><b>cluster/</b>: Primero el clúster, con kind.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/cluster/.terraform.lock.hcl): La versión exacta de los providers.
- [`main.tf`](../infra/local/cluster/main.tf): Crea el clúster y carga las imágenes.
- [`outputs.tf`](../infra/local/cluster/outputs.tf): Lo que te dice al final.
- [`variables.tf`](../infra/local/cluster/variables.tf): Lo que puedes elegir.
- [`versions.tf`](../infra/local/cluster/versions.tf): Las versiones de Terraform y de los providers.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>logs/</b>: Donde la API en Python escribe sus logs. Nunca entran al repositorio.</summary>
<blockquote>

- [`.gitkeep`](../logs/.gitkeep): Vacío: solo hace que la carpeta exista.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: Un robot que usa la API como lo haría una persona, y escribe un informe.</summary>
<blockquote>

- [`__init__.py`](../qa/__init__.py): Hace de la carpeta un paquete de Python.
- [`conftest.py`](../qa/conftest.py): Arranca una base de datos y la API que pidas, y escribe el informe al final.
- [`report.py`](../qa/report.py): Junta cada verificación y dibuja el informe.
- [`test_api_qa.py`](../qa/test_api_qa.py): El recorrido entero por la API, cada paso sobre el anterior.
- [`test_both_qa.py`](../qa/test_both_qa.py): Las dos API al mismo tiempo, en una sola base de datos.
- [`test_image_qa.py`](../qa/test_image_qa.py): Las imágenes finales: sin root, y el servidor MCP responde.
- [`test_swagger_qa.py`](../qa/test_swagger_qa.py): Hace login en la página `/docs`, en un navegador real.
- [`test_tls_qa.py`](../qa/test_tls_qa.py): La API se niega a arrancar con el certificado equivocado.

</blockquote>
</details>

<details>
<summary><b>scripts/</b>: Herramientas para quien trabaja en el proyecto. Nada de aquí se ejecuta en producción.</summary>
<blockquote>

- [`check_docs.py`](../scripts/check_docs.py): Revisa los enlaces de la documentación, y que los tres idiomas tengan la misma estructura.
- [`check_site.py`](../scripts/check_site.py): Sigue cada enlace del sitio, y dibuja cada diagrama en un navegador.
- [`check_text.py`](../scripts/check_text.py): Revisa gramática y ortografía, con LanguageTool.
- [`export_openapi.py`](../scripts/export_openapi.py): Escribe el contrato a partir del código Python, y las copias de Go.
- [`go_test.sh`](../scripts/go_test.sh): Ejecuta las pruebas de Go en las dos bases de datos, con el mínimo de cobertura.
- [`k8s_netpol_check.sh`](../scripts/k8s_netpol_check.sh): Demuestra las políticas de red en un clúster desechable.
- [`k8s_probe.py`](../scripts/k8s_probe.py): Lo que esa verificación ejecuta dentro del clúster.
- [`languagetool.sh`](../scripts/languagetool.sh): Descarga e inicia LanguageTool.
- [`project_tree.py`](../scripts/project_tree.py): Escribe este mapa, y falla cuando un archivo no tiene frase.
- [`switch_database.sh`](../scripts/switch_database.sh): Pasa una instalación de Compose a la otra base de datos, con camino de vuelta.
- [`text_check.toml`](../scripts/text_check.toml): Las palabras en que LanguageTool se equivoca, cada una con su motivo.
- [`tree.toml`](../scripts/tree.toml): Las frases de este mapa, en los tres idiomas.

</blockquote>
</details>

<details>
<summary><b>site/</b>: El sitio, hecho con los textos de <code>docs/</code>. Ningún texto de la documentación se copia aquí.</summary>
<blockquote>

- [`.gitignore`](../site/.gitignore): Lo que crea el build, páginas incluidas.
- [`astro.config.mjs`](../site/astro.config.mjs): El menú y el aspecto.
- [`home.es-419.md`](../site/home.es-419.md): La página de inicio: el único texto que solo está en el sitio.
- [`package-lock.json`](../site/package-lock.json), [`package.json`](../site/package.json): Los paquetes, en versiones exactas, y el Node que lo arma.
- [`prepare.mjs`](../site/prepare.mjs): Arma las páginas a partir de los textos: el título, la carpeta de cada idioma y los enlaces.
- [`settings.mjs`](../site/settings.mjs): Su dirección, sus idiomas, y a qué versión llevan los enlaces al código.

<details>
<summary><b>src/</b>: Lo que lee Starlight, el generador del sitio.</summary>
<blockquote>

- [`content.config.ts`](../site/src/content.config.ts): Le dice a Starlight dónde están las páginas.
- [`site.css`](../site/src/site.css): Nuestros colores, y cómo caben los badges y los diagramas.

<details>
<summary><b>components/</b>: Las partes de Starlight que cambiamos: una.</summary>
<blockquote>

- [`MarkdownContent.astro`](../site/src/components/MarkdownContent.astro): Dibuja los diagramas de Mermaid.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>src/</b>: El código en Python.</summary>
<blockquote>


<details>
<summary><b>dummy_user_manager/</b>: El paquete: la API, las migraciones, el servidor MCP y los comandos.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/__init__.py): Lo que el paquete les muestra a los demás.
- [`main.py`](../src/dummy_user_manager/main.py): Empieza a leer aquí: la aplicación, qué pasa cuando arranca y se detiene, y las verificaciones de salud.

<details>
<summary><b>_scripts/</b>: Los comandos, como <code>uv run serve</code>. Cada uno tiene el nombre de su archivo, con guiones.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/_scripts/__init__.py): Lo que el paquete les muestra a los demás.
- [`clean.py`](../src/dummy_user_manager/_scripts/clean.py): Borra las cachés y los logs del propio proyecto.
- [`create_admin.py`](../src/dummy_user_manager/_scripts/create_admin.py): Crea un admin.
- [`mcp_server.py`](../src/dummy_user_manager/_scripts/mcp_server.py): Inicia el servidor MCP para una persona, por stdio.
- [`mcp_server_http.py`](../src/dummy_user_manager/_scripts/mcp_server_http.py): Inicia el servidor MCP como servicio.
- [`migrate.py`](../src/dummy_user_manager/_scripts/migrate.py): Espera la base de datos y pone las tablas al día.
- [`migrate_db.py`](../src/dummy_user_manager/_scripts/migrate_db.py): Copia todo a la otra base de datos.
- [`migrate_from_duckdb.py`](../src/dummy_user_manager/_scripts/migrate_from_duckdb.py): Trae los datos de una instalación 2.x, una vez.
- [`seed.py`](../src/dummy_user_manager/_scripts/seed.py): Crea los 26 usuarios inventados.
- [`serve.py`](../src/dummy_user_manager/_scripts/serve.py): Arranca la API.

</blockquote>
</details>

<details>
<summary><b>api/</b>: La capa HTTP. Aquí no van reglas de negocio ni SQL.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/__init__.py): Lo que el paquete les muestra a los demás.
- [`dependencies.py`](../src/dummy_user_manager/api/dependencies.py): Une las partes, y decide quién está detrás de un token y qué puede llamar.
- [`docs.py`](../src/dummy_user_manager/api/docs.py): Sirve `/docs` y `/redoc`.
- [`middleware.py`](../src/dummy_user_manager/api/middleware.py): Lo que rodea a cada solicitud: encabezados, el límite de tamaño, errores inesperados.
- [`responses.py`](../src/dummy_user_manager/api/responses.py): Los errores que cada ruta dice que puede dar.

<details>
<summary><b>pages/</b>: Las páginas de <code>/docs</code> y <code>/redoc</code>.</summary>
<blockquote>

- [`docs.html`](../src/dummy_user_manager/api/pages/docs.html), [`oauth2-redirect.html`](../src/dummy_user_manager/api/pages/oauth2-redirect.html), [`redoc.html`](../src/dummy_user_manager/api/pages/redoc.html): Una página pequeña que carga Swagger UI o ReDoc, en su versión exacta.

</blockquote>
</details>

<details>
<summary><b>routes/</b>: Un archivo por tema. Una ruta llama a un service y traduce sus errores.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/routes/__init__.py): Lo que el paquete les muestra a los demás.
- [`auth.py`](../src/dummy_user_manager/api/routes/auth.py): Login, refresh y logout.
- [`invites.py`](../src/dummy_user_manager/api/routes/invites.py): Las rutas de las invitaciones.
- [`personal_tokens.py`](../src/dummy_user_manager/api/routes/personal_tokens.py): Las rutas de los tokens personales.
- [`users.py`](../src/dummy_user_manager/api/routes/users.py): Las rutas de los usuarios.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>clients/</b>: Llamadas a otros servicios.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/clients/__init__.py): Lo que el paquete les muestra a los demás.
- [`pwned_passwords.py`](../src/dummy_user_manager/clients/pwned_passwords.py): Le pregunta a Pwned Passwords si una contraseña se filtró, sin decirle cuál.

</blockquote>
</details>

<details>
<summary><b>core/</b>: Lo que puede usar cada capa.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/core/__init__.py): Lo que el paquete les muestra a los demás.
- [`config.py`](../src/dummy_user_manager/core/config.py): Cada configuración, su valor por defecto y su error.
- [`exceptions.py`](../src/dummy_user_manager/core/exceptions.py): Los errores del dominio, como "este es el último admin".

</blockquote>
</details>

<details>
<summary><b>db/</b>: Conexiones, transacciones y migraciones. Las consultas están en <code>repositories/</code>.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/__init__.py): Lo que el paquete les muestra a los demás.
- [`connection.py`](../src/dummy_user_manager/db/connection.py): Abre las conexiones a lo que diga `DATABASE_URL`.
- [`copy.py`](../src/dummy_user_manager/db/copy.py): Copia una base de datos en la otra, y compara cada fila.
- [`database.py`](../src/dummy_user_manager/db/database.py): Presta conexiones, y ejecuta otra vez una transacción después de un deadlock.
- [`migrate.py`](../src/dummy_user_manager/db/migrate.py): Ejecuta las migraciones, hacia arriba y hacia abajo.
- [`mysql_ddl.py`](../src/dummy_user_manager/db/mysql_ddl.py): Permite que una migración que quedó a medias en MySQL se ejecute otra vez.

<details>
<summary><b>engines/</b>: Lo que cambia entre las dos bases de datos, y nada que compartan.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/engines/__init__.py): Lo que el paquete les muestra a los demás.
- [`base.py`](../src/dummy_user_manager/db/engines/base.py): La lista de lo que cambia.
- [`mysql.py`](../src/dummy_user_manager/db/engines/mysql.py): Lo que es solo de MySQL.
- [`postgresql.py`](../src/dummy_user_manager/db/engines/postgresql.py): Lo que es solo de PostgreSQL.

</blockquote>
</details>

<details>
<summary><b>migrations/</b>: Cómo se hicieron las tablas, paso a paso.</summary>
<blockquote>

- [`env.py`](../src/dummy_user_manager/db/migrations/env.py): Cómo se conecta Alembic, y el bloqueo que hace que las ejecuciones se turnen.
- [`script.py.mako`](../src/dummy_user_manager/db/migrations/script.py.mako): El modelo de una migración nueva.

<details>
<summary><b>versions/</b>: Un archivo por paso. El que ya se publicó nunca cambia.</summary>
<blockquote>

- [`0001_initial_schema.py`](../src/dummy_user_manager/db/migrations/versions/0001_initial_schema.py), [`0002_personal_access_tokens.py`](../src/dummy_user_manager/db/migrations/versions/0002_personal_access_tokens.py), [`0003_pending_users_and_invites.py`](../src/dummy_user_manager/db/migrations/versions/0003_pending_users_and_invites.py), [`0004_comments.py`](../src/dummy_user_manager/db/migrations/versions/0004_comments.py): El cambio de su nombre, para las dos bases de datos, con el camino de vuelta.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>mcp_server/</b>: El servidor MCP. Un cliente de la API: nunca abre la base de datos.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/mcp_server/__init__.py): Lo que el paquete les muestra a los demás.
- [`api_client.py`](../src/dummy_user_manager/mcp_server/api_client.py): Llama a la API con el token personal.
- [`config.py`](../src/dummy_user_manager/mcp_server/config.py): Su configuración.
- [`confirmation.py`](../src/dummy_user_manager/mcp_server/confirmation.py): La pregunta que responde una persona antes de un cambio.
- [`http_service.py`](../src/dummy_user_manager/mcp_server/http_service.py): El mismo servidor para varias personas, por HTTP.
- [`server.py`](../src/dummy_user_manager/mcp_server/server.py): El servidor y sus tools que solo leen.
- [`tool_calls.py`](../src/dummy_user_manager/mcp_server/tool_calls.py): Cómo una tool llama a la API, y qué puede volver.
- [`write_tools.py`](../src/dummy_user_manager/mcp_server/write_tools.py): Las tools que cambian usuarios.

</blockquote>
</details>

<details>
<summary><b>repositories/</b>: El único lugar con las consultas. Ninguna regla sobre quién puede hacer qué.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/repositories/__init__.py): Lo que el paquete les muestra a los demás.
- [`invite_repository.py`](../src/dummy_user_manager/repositories/invite_repository.py): El SQL de las invitaciones.
- [`personal_token_repository.py`](../src/dummy_user_manager/repositories/personal_token_repository.py): El SQL de los tokens personales.
- [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py): El SQL de los refresh tokens.
- [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py): El SQL de los usuarios, con los bloqueos.

</blockquote>
</details>

<details>
<summary><b>schemas/</b>: La forma de lo que entra y de lo que sale, y las reglas de cada campo.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/schemas/__init__.py): Lo que el paquete les muestra a los demás.
- [`common.py`](../src/dummy_user_manager/schemas/common.py): Salud y errores.
- [`invite.py`](../src/dummy_user_manager/schemas/invite.py): Invitaciones.
- [`personal_token.py`](../src/dummy_user_manager/schemas/personal_token.py): Tokens personales, y sus alcances.
- [`user.py`](../src/dummy_user_manager/schemas/user.py): Usuarios, y qué nombres, correos y contraseñas son válidos.

</blockquote>
</details>

<details>
<summary><b>services/</b>: Las reglas de negocio. Aquí no van HTTP ni SQL.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/services/__init__.py): Lo que el paquete les muestra a los demás.
- [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py): Login, refresh, logout, y quién está detrás de un token.
- [`invite_service.py`](../src/dummy_user_manager/services/invite_service.py): Las reglas de las invitaciones.
- [`personal_token_service.py`](../src/dummy_user_manager/services/personal_token_service.py): Las reglas de los tokens personales.
- [`token_service.py`](../src/dummy_user_manager/services/token_service.py): Firma access tokens, y cambia refresh tokens.
- [`user_service.py`](../src/dummy_user_manager/services/user_service.py): Usuarios, contraseñas, el bloqueo y el último admin.

</blockquote>
</details>

<details>
<summary><b>utils/</b>: Pequeños ayudantes para el log.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/utils/__init__.py): Lo que el paquete les muestra a los demás.
- [`describe_error.py`](../src/dummy_user_manager/utils/describe_error.py): Dice qué es un error, sin su texto, que puede tener un secreto.
- [`loggable.py`](../src/dummy_user_manager/utils/loggable.py): Hace que un texto que vino de afuera sea seguro para el log.
- [`setup_logger.py`](../src/dummy_user_manager/utils/setup_logger.py): Configura el log.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>tests/</b>: Las pruebas en Python, en un PostgreSQL y un MySQL reales. Un archivo por tema.</summary>
<blockquote>

- [`__init__.py`](../tests/__init__.py): Hace de la carpeta un paquete de Python.
- [`conftest.py`](../tests/conftest.py): Lo que comparten las pruebas: las bases de datos, los usuarios y un Pwned Passwords de mentira.
- [`test_api.py`](../tests/test_api.py): Quién puede llamar a cada ruta.
- [`test_breached_passwords.py`](../tests/test_breached_passwords.py): Contraseñas filtradas, y cuando la verificación no responde.
- [`test_chart.py`](../tests/test_chart.py): Lo que crea el chart para cada opción.
- [`test_check_site.py`](../tests/test_check_site.py): Se encuentra un enlace roto del sitio.
- [`test_compose.py`](../tests/test_compose.py): Lo que hace Compose con cada `.env`.
- [`test_concurrency.py`](../tests/test_concurrency.py): Dos solicitudes a la vez. Cada prueba falla sin su bloqueo.
- [`test_config.py`](../tests/test_config.py): La configuración y el log.
- [`test_contract.py`](../tests/test_contract.py): Cada solicitud grabada, y cómo grabarlas otra vez.
- [`test_data_dictionary.py`](../tests/test_data_dictionary.py): La página del modelo de datos contra la base de datos real.
- [`test_database.py`](../tests/test_database.py): `DATABASE_URL`, y el arranque con una base de datos real.
- [`test_engines.py`](../tests/test_engines.py): Lo que cada base de datos hace a su manera, con deadlocks y servidores muertos.
- [`test_errors.py`](../tests/test_errors.py): Los cuerpos de los errores, y la verificación de readiness.
- [`test_go_matches_python.py`](../tests/test_go_matches_python.py): La API en Go contra la de Python, en solicitudes rotas aleatorias que ningún caso podría listar. Solo con `--api go`.
- [`test_invites.py`](../tests/test_invites.py): Usuarios sin contraseña, e invitaciones.
- [`test_mcp_http.py`](../tests/test_mcp_http.py): El servidor MCP como servicio, con varias personas a la vez.
- [`test_mcp_server.py`](../tests/test_mcp_server.py): Las tools de MCP que leen.
- [`test_mcp_write_tools.py`](../tests/test_mcp_write_tools.py): Las tools de MCP que cambian usuarios, y la pregunta antes de cada cambio.
- [`test_middleware.py`](../tests/test_middleware.py): Los encabezados de seguridad y el límite de tamaño.
- [`test_migrate_db.py`](../tests/test_migrate_db.py): La copia entre las bases de datos, en las dos direcciones.
- [`test_migrate_from_duckdb.py`](../tests/test_migrate_from_duckdb.py): La copia de una instalación 2.x.
- [`test_migrations.py`](../tests/test_migrations.py): Cada migración, hacia arriba y hacia abajo, y varias a la vez.
- [`test_personal_tokens.py`](../tests/test_personal_tokens.py): Tokens personales, y qué puede hacer cada uno en cada ruta.
- [`test_pins.py`](../tests/test_pins.py): [Jesús, el portero](xok.es-419.md#el-portero): una versión escrita en dos lugares es igual en los dos.
- [`test_project_tree.py`](../tests/test_project_tree.py): Este mapa falla cuando debe.
- [`test_properties.py`](../tests/test_properties.py): Las reglas de cada campo, con valores al azar.
- [`test_repository.py`](../tests/test_repository.py): El SQL y los bloqueos de fila.
- [`test_schemas.py`](../tests/test_schemas.py): Qué nombres, correos y contraseñas se aceptan.
- [`test_scripts.py`](../tests/test_scripts.py): Los comandos.
- [`test_service.py`](../tests/test_service.py): Las reglas de los usuarios, y el bloqueo.
- [`test_service_roles.py`](../tests/test_service_roles.py): Los roles, y el último admin.
- [`test_switch_database.py`](../tests/test_switch_database.py): El script que cambia de base de datos, fallando en cada paso.
- [`test_tokens.py`](../tests/test_tokens.py): Access y refresh tokens, y el robado.
- [`tls.py`](../tests/tls.py): Crea certificados en el momento, para que no haya ninguno en el repositorio.

</blockquote>
</details>
