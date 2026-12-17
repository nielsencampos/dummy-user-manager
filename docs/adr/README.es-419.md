# Decisiones

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · **Español (Latinoamérica)**

Un ADR (del inglés *architecture decision record*) es una nota corta sobre una decisión: cuál era la situación, qué opciones había, cuál se
eligió y cuánto cuesta. El código muestra *qué* se hizo. Estas páginas guardan el *porqué*, que es lo primero que se olvida.

Aquí están solo las decisiones que alguien, con buenas razones, podría haber tomado de otra manera. Cada una cuenta también su lado malo.

| | Decisión | En una frase |
|---|---|---|
| 1 | [Dos API, un contrato grabado](0001-two-apis-one-recorded-contract.es-419.md) | Las respuestas exactas de una API son la prueba de la otra |
| 2 | [Un SQL para dos bases de datos, y ningún ORM](0002-one-sql-for-two-databases.es-419.md) | Las consultas se escriben una vez; lo que cambia está detrás de una interfaz pequeña |
| 3 | [Un solo dueño para el esquema](0003-one-owner-for-the-schema.es-419.md) | Solo `migrate` toca las tablas, antes de que arranque la API |
| 4 | [Las condiciones de carrera se resuelven en la base de datos](0004-races-are-settled-in-the-database.es-419.md) | Bloqueos de fila, en un orden fijo, en transacciones que pueden ejecutarse otra vez |
| 5 | [El último admin nunca se bloquea](0005-the-last-admin-is-never-blocked.es-419.md) | Mejor dejar que alguien intente adivinar, despacio, que dejar que cierre el sistema |
| 6 | [Access tokens cortos, refresh tokens guardados](0006-short-access-tokens-and-stored-refresh-tokens.es-419.md) | Una sesión que se puede terminar, y una copia que se delata |
| 7 | [Un programa nunca tiene un login en sus manos](0007-a-program-never-holds-a-login.es-419.md) | Un token personal no crea otro, no define una contraseña y no lee una invitación |
| 8 | [El servidor MCP es un cliente de la API](0008-mcp-server-is-a-client.es-419.md) | No tiene cómo esquivar las reglas, y primero le pregunta a una persona |
| 9 | [Go con la biblioteca estándar](0009-go-with-the-standard-library.es-419.md) | Ningún framework, y el precio de imitar los detalles de otro lenguaje |
| 10 | [La verificación de filtraciones falla abierta](0010-the-breach-check-fails-open.es-419.md) | Una caída en otro lado no detiene a los admins de aquí |
| 11 | [Cambiar de base de datos detiene la API](0011-changing-databases-stops-the-api.es-419.md) | Un minuto fuera de línea, en vez de dos bases de datos que pueden contradecirse |
| 12 | [Un pod de base de datos, y políticas probadas](0012-one-database-pod-and-tested-policies.es-419.md) | El chart hace poco por la base de datos, y demuestra lo que dice sobre la red |
| 13 | [Nadie pasa por encima del branch main](0013-nobody-bypasses-the-main-branch.es-419.md) | El dueño también espera al CI |
| 14 | [Un sitio que lee los textos donde están](0014-a-site-that-reads-the-texts-where-they-are.es-419.md) | Un solo texto, en GitHub y en el sitio, sin copia |

Las más pequeñas, como por qué uv o por qué dos verificaciones de salud, están [al final](#las-preguntas-pequeñas).

Una decisión puede cambiar. En ese caso la página vieja se queda, dice cuál la reemplazó, y la nueva recibe el número siguiente.

## Las preguntas pequeñas

Estas no necesitan una página propia, y valen para las dos API y las dos bases de datos.

**¿Por qué un pool de conexiones, en autocommit?**
Abrir una conexión cuesta un viaje de ida y vuelta por la red y trabajo en el servidor de la base de datos, así que cada copia de la API mantiene un pool, con 10 conexiones como máximo, y los repositorios toman prestada una para cada sentencia o transacción. En autocommit, una sentencia fuera de una transacción se guarda al instante: un login fallido sigue contando después de que la solicitud termina con un 401. Lo que debe ser todo o nada abre una transacción, a la vista de todos.

**¿Por qué `unblock` hace lo mismo que `reactivate`?**
Los dos dejan al usuario activo, desbloqueado y con la cuenta de logins fallidos en cero. La diferencia es para quién son: `reactivate` es para quien un admin inactivó, y `unblock`, para quien se equivocó de contraseña demasiadas veces. Como el resultado es el mismo, `unblock` llama a `reactivate`.

**¿Por qué no hay una ruta para bloquear a un usuario?**
Bloquear no es algo que haga un admin. Ocurre solo, después de `MAX_LOGIN_ATTEMPTS` contraseñas incorrectas seguidas. Para quitarle el acceso a alguien, un admin lo inactiva.

**¿Por qué no hay registro público?**
Esta API la operan los admins, así que solo ellos crean usuarios. El primer admin viene de `uv run create-admin` o de las variables `ADMIN_*`, nunca de una contraseña en el código.

**¿Por qué dos verificaciones de salud?**
`/health` solo dice que el proceso está activo, y Kubernetes reinicia el pod que falla en ella: un reinicio no arregla una base de datos caída. `/health/ready` consulta la base de datos, y el pod que falla en ella solo deja de recibir tráfico hasta que vuelve a pasar.

**¿Por qué uv?**
Instala las dependencias a partir de un lockfile, así que todos tienen las mismas versiones, crea el entorno virtual y ejecuta los comandos: una herramienta rápida en vez de tres o cuatro.

**¿Por qué loguru, y qué usa Go?**
En Python, loguru escribe en la pantalla y en un archivo con rotación, con una llamada para cada uno, donde el `logging` estándar pide más. Go ya tiene `log/slog` en su biblioteca estándar, y escribe solo en la pantalla, donde los contenedores esperan un log.

**¿Por qué PyMySQL, y no el driver de Oracle?**
PyMySQL es el más usado, su licencia es MIT, como la nuestra, y acepta una conexión que abrimos nosotros. Así la API nota en unos 10 segundos que un servidor desapareció, sin poner límite a una consulta lenta. El driver de Oracle y `mysqlclient` son GPL.

**¿Por qué la imagen en Python pesa 480 MB?**
Tiene Python, uv y los paquetes dos veces, porque pasar los archivos a otro usuario guarda una segunda copia. Podría ser más pequeña. Quedó así porque su receta es fácil de leer y la imagen también ejecuta las migraciones y los demás comandos para las dos API. Quien quiere una imagen pequeña ya tiene una, en Go, de 18 MB.
