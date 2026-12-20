# Modelo de datos

[English](data-model.md) · [Português (Brasil)](data-model.pt-BR.md) · **Español (Latinoamérica)**

Para qué sirve cada tabla y cada columna de la base de datos, con sus tipos y sus reglas. Una prueba compara esta página con la base de datos real, así que no envejece en silencio.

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

## `users`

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
| `failed_login_attempts` | `INTEGER` | `INT` | No | `0` | Contraseñas incorrectas seguidas; vuelve a 0 al iniciar sesión o cuando un admin desbloquea al usuario. Reactivar también lo pone en 0, y cambiar la propia contraseña también, donde además cuenta una contraseña actual incorrecta. Al llegar a `MAX_LOGIN_ATTEMPTS`, el usuario queda bloqueado. Nunca es negativo. No cuenta mientras el usuario está bloqueado, inactivo o pendiente. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó el usuario; se guarda en UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Último cambio en el usuario. Un inicio de sesión cuenta; una contraseña incorrecta, solo cuando bloquea al usuario. Se guarda en UTC. Lo actualiza la API, no un trigger: un cambio hecho a mano también tiene que actualizarlo. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | No | `false` | Verdadero hasta que el usuario tenga una contraseña, definida con una invitación o por un admin. Consulta [Usuarios sin contraseña](api-reference.es-419.md#usuarios-sin-contraseña). |

## `refresh_tokens`

Una fila por refresh token, que renueva una sesión sin la contraseña y funciona una sola vez. Cada inicio de sesión crea
uno, y cada renovación también. El siguiente inicio de sesión del mismo usuario elimina los que ya vencieron. Los access
tokens no están aquí ni en ninguna otra tabla: la API comprueba su firma.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 del token. El token en sí nunca se guarda. Clave primaria: un token siempre se busca por su hash. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | Quién inició sesión; eliminar al usuario elimina el token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | El token deja de funcionar en este momento; se guarda en UTC. Son `REFRESH_TOKEN_EXPIRE_DAYS` días después de su creación. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Sí: ni usado ni cancelado | - | Cuándo se usó o se canceló el token, vacío si no pasó ninguna de las dos cosas; se guarda en UTC. Hoy solo lo llena una renovación. Un cierre de sesión, una contraseña nueva, una inactivación y una renovación de un usuario bloqueado o inactivo borran la fila; volver a usar un token renovado, en una renovación o en un cierre de sesión, borra todas las filas de su usuario; una fila que canceló una versión anterior se queda hasta que vence. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó el token; se guarda en UTC. |

## `personal_access_tokens`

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

## `user_invites`

Como máximo una invitación por usuario sin contraseña, para que defina la primera. La pide un admin. La fila desaparece
cuando la invitación se usa, cuando otra la reemplaza, cuando un admin define la contraseña y cuando el usuario es
inactivado o eliminado. Una invitación vencida se queda ahí hasta que pase una de esas cosas.

| Columna | PostgreSQL | MySQL | Puede estar vacío | Valor por defecto | Qué es |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | No | - | Para quién es la invitación; eliminar al usuario elimina la invitación. Clave primaria, así que nadie tiene dos. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 de la invitación. La invitación en sí nunca se guarda. Nunca hay dos iguales. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | La invitación deja de funcionar en este momento; se guarda en UTC. Son 24 horas después de su creación. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Cuándo se creó la invitación; se guarda en UTC. |

## Índices y claves foráneas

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
