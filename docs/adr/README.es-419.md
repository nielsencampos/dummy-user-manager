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

Las más pequeñas, como por qué uv o por qué dos verificaciones de salud, están en las [Decisiones de diseño](../../README.es-419.md#decisiones-de-diseño) del README.

Una decisión puede cambiar. En ese caso la página vieja se queda, dice cuál la reemplazó, y la nueva recibe el número siguiente.
