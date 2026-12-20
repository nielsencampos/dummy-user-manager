# Servidor MCP

[English](mcp-server.md) · [Português (Brasil)](mcp-server.pt-BR.md) · **Español (Latinoamérica)**

Un servidor [MCP](https://modelcontextprotocol.io) opcional permite que un host de IA como Claude Code
o Claude Desktop consulte usuarios a través de esta API y, si tú lo permites, los modifique. Por lo general, se ejecuta
en tu máquina por stdio (también puede ser [un servicio](#ejecutarlo-como-servicio)): el host lo inicia como proceso hijo, y el servidor llama a la API REST por HTTP con un
[token personal](api-reference.es-419.md#tokens-personales), como cualquier otro cliente. Nunca se conecta a la base de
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

## Cómo modificar usuarios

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
  [usuario sin contraseña](api-reference.es-419.md#usuarios-sin-contraseña), siempre con el rol `user`, y avisa que falta crear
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

## Configuración

Por stdio, el servidor lee estas variables del entorno que le da el host (no de `.env`):

| Variable | Por defecto | Descripción |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | La URL base de la API. `http` sin cifrar solo para `localhost`, `127.0.0.1` o `::1`; cualquier otro host necesita `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | Con `true`, acepta también `http` sin cifrar hacia una red privada, como `host.docker.internal`: desde un contenedor, la máquina de afuera. Nunca hacia un host público |
| `DUM_API_TOKEN` | **obligatoria** | Un [token personal](api-reference.es-419.md#tokens-personales) de la cuenta que usa el servidor. `read` es suficiente para consultar usuarios; para modificarlos hace falta `read:write` |

El token no se puede renovar: cuando vence o se revoca, las tools responden con un error que lo dice, y
tú creas otro y reinicias el servidor. Hasta la 3.x, el servidor iniciaba sesión con `DUM_API_EMAIL` y
`DUM_API_PASSWORD`; ahora se niega a arrancar mientras alguna de las dos esté definida, para que
ninguna contraseña quede olvidada en la configuración del host.

## Agregarlo a Claude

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
(`ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.1`) o construye la tuya una vez:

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

## Ejecutarlo como servicio

El mismo servidor, con las mismas tools y preguntas, también puede ejecutarse junto a la API y atender
a varias personas por HTTP. Está apagado hasta que lo inicies. Con Docker Compose, pon
`COMPOSE_PROFILES=mcp` y una `DUM_MCP_STATE_KEY` en `.env` y levanta todo de nuevo: queda en
`http://127.0.0.1:8001/mcp`, solo en esta máquina, con el resto de la tabla de abajo ya definido. En Kubernetes, instala
el chart con `mcp.enabled=true`: queda en el Service `dummy-user-manager-mcp`, puerto 80, ruta `/mcp`. Para quien está afuera, pon adelante un ingress con `https`
que conserve el encabezado `Host`, y su nombre en `mcp.allowedHosts`.

| | stdio (`mcp-server`) | Servicio (`mcp-server-http`) |
|---|---|---|
| Quién lo inicia | el host de cada persona | quien instala la API, una sola vez |
| Qué necesita cada persona | Docker, o este repositorio y `uv` | la URL del servicio |
| Dónde está el token | en el entorno del servidor | en cada solicitud; el servicio no tiene uno propio |
| Cuándo elegirlo | es solo para ti, o tu host es Claude Desktop | varias personas lo usan desde Claude Code, o sus máquinas no llegan a la API |

Desde el código:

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
- **Límites:** 64 KiB, 60 segundos y unos 16 KiB de encabezados por solicitud. `GET /health` dice que el proceso está activo, sin
  pedir token, y no revisa la API.
- **TLS y el límite de solicitudes van en el ingress.** Los tokens viajan en cada solicitud: nunca
  expongas el servicio sin `https`.

## Notas de seguridad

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
