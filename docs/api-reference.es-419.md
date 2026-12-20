# Referencia de la API

[English](api-reference.md) · [Português (Brasil)](api-reference.pt-BR.md) · **Español (Latinoamérica)**

Todas las rutas, con lo que recibe y lo que responde cada una. Las dos API, Python y Go, dan las mismas respuestas. Una API en marcha también muestra esto en una página interactiva, en `/docs`.

En los ejemplos, pon una contraseña tuya en lugar de `<contraseña>`: las de siempre, como `Secret@123`, están en filtraciones conocidas y reciben un `422`.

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

## Autenticación

Inicia sesión con el flujo de contraseña de OAuth2: un formulario con el email en `username`.

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin@example.com" -d "password=<contraseña>"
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

El logout termina el refresh token (`POST /auth/logout` con el mismo cuerpo, responde `204`). El
access token sigue siendo válido hasta que vence, así que dale una duración corta.

- Los refresh tokens son cadenas aleatorias que se guardan solo como hashes SHA-256 y vencen después
  de `REFRESH_TOKEN_EXPIRE_DAYS`.
- Volver a mandar un refresh token que ya se cambió, en un refresh o en un logout, elimina todos
  los refresh tokens de ese usuario: significa que el token se filtró. Por eso, haz logout con el
  más nuevo.
- Cambiar una contraseña, inactivar y eliminar un usuario revocan sus refresh tokens.
- Un refresh token que terminó sin cambiarse (en un logout, una contraseña nueva, una inactivación
  o un refresh de un usuario bloqueado o inactivo) solo se rechaza si aparece de nuevo: las
  sesiones abiertas desde entonces siguen.
- El login elimina de la base de datos los refresh tokens vencidos del usuario.
- Cada solicitud vuelve a leer el usuario, así que un usuario bloqueado, inactivo o eliminado pierde
  el acceso de inmediato, incluso con un access token válido.
- Una contraseña incorrecta recibe el mismo `401` tanto si el email es desconocido como si el usuario
  está bloqueado o inactivo; el `403` para un usuario bloqueado o inactivo solo llega con la
  contraseña correcta. Así, la API no revela qué cuentas existen ni en qué estado están.
- Una contraseña actual incorrecta en `PUT /users/me/password` cuenta como una contraseña incorrecta
  en el login, para el mismo `MAX_LOGIN_ATTEMPTS`. La que bloquea la cuenta todavía recibe `400`, y
  cada solicitud siguiente, incluso con el mismo token, recibe `403`. Un cambio que funciona pone la
  cuenta en cero. El bloqueo no termina los refresh tokens, pero un usuario bloqueado no puede hacer
  refresh.

## Tokens personales

Un programa, como el [servidor MCP](mcp-server.es-419.md), no debería guardar tu contraseña. Inicia sesión y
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

## Crear un usuario

```http
POST /users
Authorization: Bearer <access token de un admin>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "<contraseña>",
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

## Usuarios sin contraseña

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
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "<contraseña>"}'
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

## Listar usuarios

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

## Parámetros de consulta

| Parámetro | Tipo | Por defecto | Descripción |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Registros por devolver (máximo: 100) |
| `offset` | int | 0 | Registros por omitir |
| `name` | string | — | Filtrar por nombre (coincidencia parcial) |
| `email` | string | — | Filtrar por email (coincidencia parcial) |
| `is_active` | bool | — | Filtrar por estado activo |

## Reglas de validación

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

## Respuestas de error

| Estado | Situación |
|--------|----------|
| `400 Bad Request` | La contraseña actual es incorrecta en un cambio de contraseña; la invitación no funciona; un cuerpo que no se puede leer, como uno con caracteres dañados |
| `401 Unauthorized` | Email o contraseña inválidos; token ausente, inválido, vencido o revocado |
| `403 Forbidden` | El usuario está bloqueado o inactivo (en el login, solo con la contraseña correcta); la ruta es solo para admins; el token personal no lo permite |
| `404 Not Found` | El usuario no existe; no tienes ningún token personal con ese ID |
| `409 Conflict` | El email ya está registrado; la acción dejaría el sistema sin ningún admin que pueda iniciar sesión; ya tienes 20 tokens personales; una invitación para quien ya tiene contraseña, está bloqueado o está inactivo |
| `413 Content Too Large` | El cuerpo de la solicitud pasa de 16 KiB |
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
