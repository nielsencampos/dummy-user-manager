<p align="center">
  <img src="assets/logo.svg" alt="Logo de Dummy User Manager: un pato de hule amarillo, con corbata, junto a la elección: Python o Go, PostgreSQL o MySQL" width="640">
</p>

# Dummy User Manager

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · **Español (Latinoamérica)**

> **Nadie necesita otro gestor de usuarios. Hasta que ve este.**

Elige la API: Python o Go. Elige la base de datos: PostgreSQL o MySQL, local o externa. Todas las combinaciones dan las mismas respuestas, y más de 1.400 solicitudes grabadas lo comprueban.
Listo para Docker Compose y Kubernetes, con Helm y Terraform. Exagerado a propósito.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Versión](https://img.shields.io/github/v/release/nielsencampos/dummy-user-manager?label=versi%C3%B3n)](https://github.com/nielsencampos/dummy-user-manager/releases)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue)](LICENSE)

[Empieza aquí](#primeros-pasos) · [Léelo en el sitio, con buscador](https://nielsencampos.github.io/dummy-user-manager/es-419/) · [¿Por qué tanto?](docs/xok.es-419.md)

*El pato más políglota de GitHub: habla Python y Go, PostgreSQL y MySQL, y dice cuac, quack y quá sin acento. También es perfeccionista: no entra al agua hasta que el CI está en verde.*

## ¿Qué es esto?

Una API REST pequeña de gestión de usuarios: personas, contraseñas y dos roles, admin y usuario. Son cuatro tablas y 21 endpoints. La diferencia está en todo lo que los rodea:

- **Un login listo para el mundo real:** tokens JWT cortos que se renuevan, bloqueo después de cinco contraseñas incorrectas y rechazo de las contraseñas que ya se filtraron.
- **Tokens personales** para programas, e **invitaciones** para que cada persona elija su propia contraseña.
- **Un contrato que vale para las dos API**, la de Python (FastAPI) y la de Go (solo la biblioteca estándar para HTTP): un archivo [OpenAPI](api/openapi.yaml) y las [solicitudes grabadas](docs/architecture.es-419.md#cómo-sabemos-que-las-dos-api-son-iguales), cada una con su respuesta exacta.
- **Reglas de red en Kubernetes** (NetworkPolicies) [probadas de verdad](#infraestructura), y [pruebas con pytest y Go](docs/quality.es-419.md) en las dos bases de datos.
- **Un servidor MCP**, para que Claude Code u otro asistente consulte usuarios y, si lo dejas, los modifique.

**¿Para quién es?** Para quien quiere aprender de un ejemplo completo que se puede leer, para quien necesita un punto de partida (el repositorio es una [plantilla](#usarlo-como-plantilla)) y para quien quiere probar algo contra una API de verdad.

**¿Hacía falta todo esto?** No. Para un puñado de usuarios, alcanza con una tabla y una tarde. [Aquí está el porqué](docs/xok.es-419.md), con lo que basta para la mayoría de los proyectos.

### Contenido

- **Instalar:** [Primeros pasos](#primeros-pasos) · [Elige tu combinación](#elige-tu-combinación) · [Con Docker](#ejecutar-con-docker) · [Desde el código](#ejecutar-desde-el-código) · [En Kubernetes](#ejecutar-en-kubernetes)
- **Usar:** [Configuración](#configuración) · [Actualizar](#actualizar) · [Pasar a la otra base de datos](#pasar-a-la-otra-base-de-datos) · [Servidor MCP](#servidor-mcp)
- **Antes de abrirlo al mundo:** [Seguridad](#seguridad)
- **Ir más lejos:** [Infraestructura](#infraestructura) · [Usarlo como plantilla](#usarlo-como-plantilla) · [Documentación](#documentación)

## Primeros pasos

Solo necesitas Git y Docker, con Compose 2.24 o posterior.

```bash
git clone https://github.com/nielsencampos/dummy-user-manager.git && cd dummy-user-manager
cp docker/examples/python-postgresql.env .env   # ahora completa sus cinco líneas vacías
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Las cinco líneas de `.env`:

- **`JWT_SECRET_KEY` y `POSTGRES_PASSWORD`:** ejecuta `openssl rand -hex 32` dos veces, una para cada una.
- **`ADMIN_NAME`, `ADMIN_EMAIL` y `ADMIN_PASSWORD`:** con ellos vas a entrar. El nombre necesita un apellido. La contraseña, de 8 a 32 caracteres, con mayúscula,
  minúscula, número y símbolo. Escríbela entre comillas simples: sin ellas, Compose lee un `$` como el comienzo de una variable.

Abre <http://localhost:8000/docs>, haz clic en **Authorize** y entra con el email (en el campo `username`) y la contraseña. Listo, la API es tuya.

¿Quieres compañía? En otra terminal, este comando crea 26 usuarios inventados, uno por cada letra del alfabeto, menos la eñe. Sus contraseñas son públicas, así que es solo para jugar en tu máquina:

```bash
docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate seed
```

## Elige tu combinación

Todas hacen lo mismo, y después puedes cambiar de idea.

| API | Base de datos | Con Docker, copia a `.env` | En Kubernetes, agrega a `helm install` |
|---|---|---|---|
| Python | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env) | nada, es el valor por defecto |
| Python | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) | `--set database.engine=mysql` |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) | `--set api.implementation=go` |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) | `--set api.implementation=go --set database.engine=mysql` |
| cualquiera | una que ya corre en otro lugar | `DUM_DATABASE=external` y la [`DATABASE_URL`](#una-base-de-datos-externa-con-docker) | `--set database.mode=external` y [un Secret con la URL](#base-de-datos-externa-databasemodeexternal) |

- **Si tienes dudas**, quédate con la primera fila.
- **¿Python o Go?** La de Python es la mejor para leer y modificar: con Docker, se recarga sola cuando cambias el código. La de Go es para una máquina pequeña.
- **¿PostgreSQL o MySQL?** La que ya conoces. Sin preferencia, PostgreSQL, que ocupa mucho menos. Siempre son PostgreSQL 19 y MySQL 9.7 LTS. MariaDB no es compatible.

En reposo, cada parte ocupa más o menos esto:

| | Memoria | Imagen |
|---|---|---|
| API en Python | 100 MB (150 con Docker Compose, por la recarga automática) | 480 MB |
| API en Go | menos de 20 MB | 18 MB |
| PostgreSQL | de 35 a 60 MB | la oficial |
| MySQL | de 450 a 500 MB | la oficial |
| Servidor MCP, opcional | 75 MB | 345 MB |

## Ejecutar con Docker

`.env` decide qué se levanta:

| En `.env` | Valores | Qué decide |
|---|---|---|
| `DUM_API` | `python` (por defecto), `go` | La API |
| `DUM_DATABASE` | `postgresql` (por defecto), `mysql`, `external` | La base de datos: un contenedor aquí o una que ya corre en otro lugar |
| `COMPOSE_PROFILES` | vacío (por defecto), `mcp` | Si también se levanta el [servidor MCP](#servidor-mcp). Necesita además `DUM_MCP_STATE_KEY`, un secreto aleatorio |

- **Para cambiar de API**, cambia `DUM_API` y ejecuta el mismo comando. Los usuarios, las contraseñas y las sesiones están en la base de datos.
- **Para cambiar de base de datos**, no edites solo `.env`: la otra empezaría vacía. [Un script se lleva los datos](#pasar-a-la-otra-base-de-datos).
- **Los datos** quedan en un volumen, `pgdata` o `mysqldata`. `down` lo conserva. `down -v` borra todo.
- **`--env-file .env` siempre hace falta:** las contraseñas solo están escritas ahí.
- **El puerto 8000 queda abierto a tu red**, sin HTTPS. Lee [lo que te toca a ti](#lo-que-te-toca-a-ti) antes de usarlo en una máquina a la que llegan otras personas.
- **Después del primer login**, quita las tres líneas `ADMIN_*` de `.env`.

### Una base de datos externa, con Docker

Define `DUM_DATABASE=external` y la URL completa. Su comienzo ya dice cuál es la base de datos:

```bash
DATABASE_URL=postgresql://user:password@db.example.com:5432/dummy_user_manager
DATABASE_URL=mysql://user:password@db.example.com:3306/dummy_user_manager
```

- **Usa solo letras y números en la contraseña**, o codifícala para URL.
- **`127.0.0.1` no sirve aquí:** dentro de un contenedor es el propio contenedor, no tu máquina.
- **Verifica el certificado del servidor:** `PGSSLMODE=verify-full` y `PGSSLROOTCERT` en PostgreSQL, o `MYSQL_SSL_CA` en MySQL, con la ruta absoluta del archivo de la CA. Sin
  esto, nada prueba que el servidor es el correcto. La URL de MySQL no acepta opciones, y un MySQL sin TLS se rechaza.

## Ejecutar desde el código

Para trabajar en la API en Python. Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/), Python 3.13 o posterior, y Docker para la base de datos.

```bash
uv sync
cp .env.example .env            # completa JWT_SECRET_KEY y POSTGRES_PASSWORD

docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
uv run --env-file .env migrate        # crea las tablas; ejecútalo de nuevo después de cada actualización
uv run --env-file .env create-admin   # pide el nombre, el email y la contraseña
uv run serve                          # http://localhost:8000
```

- **Con MySQL:** en `.env`, define `DUM_DATABASE=mysql` y `MYSQL_PASSWORD`, y usa la línea `DATABASE_URL` de MySQL en lugar de la de PostgreSQL: ya está ahí, comentada. Después, `up -d mysql` en lugar de
  `up -d postgres`.
- **La API en Go** está en [`go/`](go). Con las tablas ya creadas, `(cd go && go run ./cmd/api)` la inicia. Lee las variables del entorno, nunca `.env`.
- **Si `migrate` se detiene**, ejecútalo de nuevo: termina lo que faltó. Si el mensaje habla de una tabla en uso, termina antes la transacción que alguien dejó abierta en la base de datos.

Los otros comandos: `uv run --env-file .env seed` crea los 26 usuarios inventados, y `uv run clean` borra las cachés y los logs del proyecto. Las pruebas están en [Calidad](docs/quality.es-419.md).

## Ejecutar en Kubernetes

Requiere Helm 3.14 y Kubernetes 1.29, o posteriores.

```bash
# El namespace, que solo acepta pods restringidos
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# La clave de la API y el primer admin, en un archivo, para que ningún secreto quede en un comando
umask 077
cat > api.env <<EOF
JWT_SECRET_KEY=$(openssl rand -hex 32)
ADMIN_NAME=Ana Admin
ADMIN_EMAIL=ana@example.com
ADMIN_PASSWORD=$(openssl rand -hex 12)Aa!1
EOF
grep ADMIN_PASSWORD api.env   # guárdala: con ella vas a entrar
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Abre http://127.0.0.1:8000/docs y entra
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

- **Cuando el admin exista**, quita las claves `ADMIN_*` del Secret. Si no estaba ahí, las notas que Helm muestra al final dicen cómo crearlo.
- **Si un pod se queda en `Init:Error`**, el motivo está en `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **La API corre en dos réplicas** y se actualiza sin dejar de responder. Cada pod crea o actualiza las tablas antes de arrancar, de a uno por vez.
- **Las reglas de red** ya vienen activadas: cada pod solo llega a lo que necesita. Dependen de un plugin de red que las aplique.

### Las opciones en Kubernetes

| Value | Con Docker es | Valores |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (por defecto), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (por defecto), `mysql`. Para una base de datos externa, lo que dice su URL |
| `database.mode` | `DUM_DATABASE=external` | `local` (por defecto), en el clúster; `external`, una que ya corre en otro lugar |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (por defecto), `true`: también ejecuta el [servidor MCP](docs/mcp-server.es-419.md#ejecutarlo-como-servicio) |
| `auth.existingSecret` | `JWT_SECRET_KEY` y `ADMIN_*` | El Secret creado arriba. Vacío: el chart genera la clave |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | Un Secret con la contraseña. Vacío: el chart la genera |
| `externalDatabase.existingSecret` | `DATABASE_URL` | Un Secret con la URL completa |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | Un Secret con la CA del servidor |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | Los nombres públicos del servidor MCP |
| `config` | las variables del mismo nombre | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` y las demás de [Configuración](#configuración) |

Todos los values están explicados en [`values.yaml`](charts/dummy-user-manager/values.yaml), incluidas la memoria y la CPU de cada pod. Un error de tipeo, o dos opciones que no combinan,
detiene la instalación con un mensaje.

**Para cambiar una opción después**, haz un upgrade solo con ella. El resto queda como estaba, y de una API a la otra no se pierde ninguna solicitud:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --wait \
  --reset-then-reuse-values --set api.implementation=go
```

Cambiar de base de datos es distinto, porque la otra empieza vacía: [estos son los pasos](docs/switch-database-kubernetes.es-419.md).

### Base de datos en el clúster (`database.mode=local`, el valor por defecto)

Un pod, con un volumen de 1 GiB en la StorageClass por defecto del clúster (sin una, el volumen queda en `Pending`). Sirve para una demostración: no hay réplica, failover ni respaldos. Para algo serio, usa una base de datos administrada o un operador como
[CloudNativePG](https://cloudnative-pg.io/), en modo externo.

- **Los datos y la contraseña sobreviven a `helm uninstall`.** Borrar el namespace borra todo.
- **Con Argo CD o `helm template`, crea tú todos los Secrets.** Renderizan sin mirar el clúster, así que cada vez se generarían secretos nuevos:

  ```bash
  umask 077
  echo "postgres-password=$(openssl rand -hex 24)" > database.env   # o mysql-password=
  kubectl -n dummy-user-manager create secret generic dum-password --from-env-file=database.env
  echo "DUM_MCP_STATE_KEY=$(openssl rand -hex 32)" > mcp.env        # solo con mcp.enabled
  kubectl -n dummy-user-manager create secret generic dum-mcp --from-env-file=mcp.env
  rm database.env mcp.env

  # y después, junto a auth.existingSecret=dum-api:
  #   --set postgresql.auth.existingSecret=dum-password   (o mysql.auth.existingSecret)
  #   --set mcp.existingSecret=dum-mcp
  ```

  La contraseña de la base de datos entra en una URL tal como está: usa solo letras y números.

### Base de datos externa (`database.mode=external`)

Para una base de datos administrada, un operador o cualquier otra que ya exista. En AWS, sigue [EKS y RDS](docs/eks-rds.es-419.md).

```bash
# url.env tiene una sola línea, con la URL completa (o mysql:// y el puerto 3306):
#   database-url=postgresql://dum:<contraseña>@db.example.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# La CA que firmó el certificado del servidor
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **Certificado:** con la CA, la API y las migraciones verifican el certificado y el nombre del servidor. Sin ella, nada prueba que es el correcto: sirve para una prueba, no para producción. No pongas
  `sslmode` en la URL de PostgreSQL, porque tendría prioridad.
- **Red:** la API solo llega a la base de datos en las direcciones de `externalDatabase.cidrs`, que son obligatorias. Son IP, nunca nombres: si la dirección de tu base de datos cambia, indica sus subredes.
  Para otro puerto, `externalDatabase.port`.

## Configuración

Todo viene de variables de entorno. Docker Compose y `uv run serve` leen `.env`, que tiene un [ejemplo comentado](.env.example). En Kubernetes van en `config`, y los secretos, en Secrets.

| Variable | Por defecto | Para qué sirve |
|----------|--------|-----------|
| `DATABASE_URL` | **obligatoria** | La base de datos: `postgresql://user:password@host:5432/database` o `mysql://user:password@host:3306/database`. Solo letras y números en la contraseña, o codifícala para URL. Con una base de datos en un contenedor, Compose la construye por su cuenta. `options` en una URL de PostgreSQL se ignora, con un aviso en el log |
| `JWT_SECRET_KEY` | **obligatoria** | La clave que firma los tokens, con al menos 32 caracteres. Si cambia, los access tokens dejan de valer |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | vacío | Crean ese admin cuando la API arranca y todavía no existe ninguno |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Cuántos minutos vive un access token. Como máximo, cien años (52.560.000) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Cuántos días vive un refresh token. Como máximo, cien años (36.500) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Contraseñas incorrectas seguidas hasta bloquear al usuario. El último admin que puede entrar nunca se bloquea |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Rechaza una contraseña nueva que ya se filtró. `warn` solo avisa en el log, y `off` lo desactiva. Necesita salida por HTTPS a `api.pwnedpasswords.com`; sin ella, la contraseña pasa, con un aviso en el log |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` o `WARNING` |
| `LOGS_PATH` | la carpeta `logs/` del proyecto | Dónde escribe la API en Python sus archivos de log. La de Go solo escribe en la salida estándar |
| `HOST` | `127.0.0.1` | Dónde escucha la API: solo en esta máquina. Docker usa `0.0.0.0`, y el chart, `::`, que son todas las direcciones, IPv4 e IPv6 |
| `PORT` | `8000` | El puerto, de 1 a 65535 |
| `RELOAD` | `false` | Recarga la API en Python cuando cambia el código. Solo para desarrollar |
| `MYSQL_SSL_CA` | vacío | La CA de un MySQL externo. Con ella se verifican el certificado y el nombre del servidor. En PostgreSQL son `PGSSLMODE` y `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | vacío | Solo con Docker: la contraseña de la base de datos del contenedor. Solo letras y números |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, vacío | Solo con Docker: [lo que levanta](#ejecutar-con-docker) |
| `SOURCE_DATABASE_URL` | vacío | Solo para [copiar los datos a mano](docs/switch-database.es-419.md#a-mano): la base de datos de origen |

Las del servidor MCP están [en su página](docs/mcp-server.es-419.md#configuración).

## Actualizar

De 3.x a 4.0.1, tu configuración queda como está: sin ninguna de las opciones nuevas, sigue siendo la API en Python con PostgreSQL, con los mismos usuarios, contraseñas y sesiones.

Con Docker, la API queda detenida unos 10 segundos:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Con Helm, tarda unos 35 segundos. Requiere Helm 3.14, y nunca uses `--reuse-values`:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **¿Vienes de 4.0.0?** El mismo comando, y nada más cambia. Algunos usuarios quizás tengan que iniciar sesión otra vez, una sola vez.
- **¿Usas el servidor MCP?** Ya no inicia sesión con email y contraseña. Crea un [token personal](docs/api-reference.es-419.md#tokens-personales) y define `DUM_API_TOKEN`.
- **¿Vas a volver a 3.x?** Hay un paso antes, para deshacer las tablas nuevas. Sin él, la versión anterior no arranca.
- **¿Vienes de 2.x, o de los manifiestos de `k8s/`?** Esos requieren más pasos, y los datos vienen contigo.

**Lee [Actualizar](docs/upgrading.es-419.md) antes de empezar:** ahí están el camino de vuelta, qué hacer si algo se detiene a la mitad y lo que cambia para quien llama a la API.

## Pasar a la otra base de datos

De PostgreSQL a MySQL, o de vuelta, con todo: usuarios, contraseñas, sesiones, tokens e invitaciones. Nadie tiene que iniciar sesión de nuevo.

### Con Docker Compose

Con la API en marcha:

```bash
scripts/switch_database.sh local      # a la otra base de datos, en un contenedor aquí
scripts/switch_database.sh external   # a una que corre en otro lugar: te pide la URL
```

- **Pregunta una vez**, después de verificar todo con la API todavía en marcha. Con pocos usuarios, la API se detiene unos 10 segundos (el script avisa 30, por si acaso).
- **Si algo falla, todo vuelve solo a la base de datos anterior**, que solo se lee y nunca se borra.

[Pasar a la otra base de datos](docs/switch-database.es-419.md) tiene los detalles y los pasos a mano, para quien no usa Compose. [En Kubernetes](docs/switch-database-kubernetes.es-419.md), el cambio lo hace el chart.

## Servidor MCP

Con él, un asistente de IA consulta los usuarios y, si lo dejas, los modifica. Es un cliente de la API como cualquier otro: todas las reglas valen para él, y ninguna contraseña pasa por el modelo.

1. Inicia sesión en la API y crea un [token personal](docs/api-reference.es-419.md#tokens-personales). El alcance `read` basta para consultar.
2. Pon esto en el `.mcp.json` de tu proyecto, para Claude Code, o en `claude_desktop_config.json`, para Claude Desktop:

   ```json
   {
     "mcpServers": {
       "dummy-user-manager": {
         "command": "docker",
         "args": [
           "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
           "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
           "ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.1"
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

3. Pregunta: "¿cuántos usuarios están bloqueados?"

- **Con un token `read:write` de un admin**, también crea y edita usuarios, los inactiva, los reactiva y les cambia el rol. Antes de cambiar quién puede entrar, te pregunta a ti, y el modelo no puede responder en tu lugar.
- **Nunca hagas commit de ese archivo:** quien tenga el token puede usar la API como si fueras tú.

[Servidor MCP](docs/mcp-server.es-419.md) tiene cada herramienta, cómo ejecutarlo sin Docker o como un servicio para varias personas, y las [notas de seguridad](docs/mcp-server.es-419.md#notas-de-seguridad).

## Seguridad

No existe una solución sin fallas. Este proyecto busca evitar cada una, encontrar pronto las que se escapen y limitar el daño. Las que conocemos están escritas en los
[límites conocidos](docs/architecture.es-419.md#límites-conocidos). ¿Encontraste otra? [Cuéntanos en privado](SECURITY.es-419.md).

### Lo que te toca a ti

La API no hace nada de esto. Ocúpate de cada punto antes de abrirla a internet, en el ingress, el gateway o el proxy que está adelante:

- **HTTPS, con HSTS.** La API solo habla HTTP sin cifrar: sin esto, las contraseñas y los tokens viajan a la vista por la red.
- **Un límite de solicitudes por IP**, sobre todo en `/auth/token` y `/auth/refresh`. Sin él:
  - alguien puede bloquear cuentas en masa, con contraseñas incorrectas a propósito;
  - la cuenta del último admin que puede entrar, que nunca se bloquea, puede ser atacada por adivinación. Revisa si aparece `Last usable admin not blocked` en el log;
  - miles de solicitudes a la vez pueden llenar la memoria, incluso sin iniciar sesión.
- **Un tiempo límite para clientes lentos.** La API en Python espera para siempre una solicitud que nunca termina. Un proxy como nginx se rinde después de 60 segundos.
- **Una contraseña nueva antes de desbloquear a alguien**, después de un ataque. El bloqueo impide el login, no los intentos: a quien acierta la contraseña de un usuario bloqueado, la API le responde que está bloqueado.
- **Respaldos de la base de datos**, si los datos importan.
- **Nunca ejecutes `seed` en un servidor público:** las contraseñas de los 26 usuarios están en el código.

### Lo que el proyecto ya hace

- **Contraseñas:** guardadas solo como un hash bcrypt. Cada una nueva se compara con las que ya se filtraron, enviando solo 5 caracteres de un hash. Nada de esto va al log.
- **Login:** un email desconocido y una contraseña incorrecta reciben la misma respuesta, así que nadie descubre por ahí quién tiene cuenta.
- **Tokens e invitaciones:** en la base de datos solo está el hash. El usuario se lee de nuevo en cada solicitud, así que bloquear o inactivar a alguien corta su acceso al instante.
- **Respuestas:** todas llevan `X-Content-Type-Options`, `X-Frame-Options` y `Referrer-Policy`. Las de JSON tienen una `Content-Security-Policy` que no permite nada, y las de `/auth` y `/users`, `no-store`. Un cuerpo de más de 16 KiB se rechaza, y los encabezados de más de unos 16 KiB también.
- **Base de datos:** cada valor va como parámetro, nunca en el texto del SQL. `DATABASE_URL` nunca aparece en el log ni en un error.
- **Contenedores:** nuestras imágenes corren sin root. En Kubernetes todos los pods, incluidas las bases de datos, siguen el perfil `restricted`: sin privilegios extra y con el disco de solo lectura.
- **Red en Kubernetes:** nadie más que la API llega a la base de datos, y la base de datos no llega a nada. La API solo sale al DNS, a su base de datos y al HTTPS de internet. Para dejar solo `api.pwnedpasswords.com`, consulta
  [cómo ajustar la salida](docs/infrastructure.es-419.md#cómo-ajustar-la-salida-de-la-api).
- **Versiones:** imágenes fijadas por digest y actions por commit. Nada cambia solo.

## Infraestructura

- **Un clúster desechable en tu máquina**, con kind y Terraform, para probar el chart.
- **Una verificación de las reglas de red**, que instala las 8 combinaciones, intenta lo que debería fallar, y después borra las reglas y lo ve funcionar.
- **La configuración de este repositorio en GitHub**, también en Terraform.

[Infraestructura](docs/infrastructure.es-419.md) muestra cómo usar cada cosa. Para la nube, hay una guía de [EKS y RDS](docs/eks-rds.es-419.md).

## Usarlo como plantilla

Haz clic en **Use this template**, arriba en la página de GitHub, y recibes un repositorio con todos los archivos y nada del historial. Algunos todavía nombran a este proyecto y a quien lo cuida:
[la lista de lo que hay que cambiar](docs/template.es-419.md) te lleva por cada uno. Y quita con confianza lo que no uses.

## Documentación

Todo se puede leer aquí o [en el sitio](https://nielsencampos.github.io/dummy-user-manager/es-419/), que tiene buscador.

**Para usarlo**

- [Referencia de la API](docs/api-reference.es-419.md): cada ruta, con ejemplos, las reglas y los errores
- [Actualizar](docs/upgrading.es-419.md): desde 3.x, desde 2.x, y cómo volver
- [Pasar a la otra base de datos](docs/switch-database.es-419.md), y [en Kubernetes](docs/switch-database-kubernetes.es-419.md)
- [Servidor MCP](docs/mcp-server.es-419.md): las herramientas, la configuración y el servicio
- [EKS y RDS](docs/eks-rds.es-419.md): el chart en AWS, con una base de datos administrada
- [Infraestructura](docs/infrastructure.es-419.md): el clúster de prueba, las reglas de red y GitHub en Terraform
- [Usarlo como plantilla](docs/template.es-419.md): qué cambiar en tu copia

**Para entenderlo**

- [Arquitectura](docs/architecture.es-419.md): cómo encaja todo, con diagramas, y los límites conocidos
- [Decisiones](docs/adr/README.es-419.md): por qué es así, y cuánto costó cada elección
- [Modelo de datos](docs/data-model.es-419.md): cada tabla y columna de la base de datos
- [Mapa del proyecto](docs/tree.es-419.md): para qué sirve cada archivo. ¿Primera vez en el código? [Sigue un login](docs/tree.es-419.md#sigue-un-login)
- [Calidad](docs/quality.es-419.md): las pruebas, el QA y cómo ejecutar cada verificación
- [El contrato](docs/contract.md): lo que deben responder las dos API (en inglés)

**¿Por qué tanto?**

<a href="docs/xok.es-419.md"><img src="assets/xok.svg" alt="Insignia XOK: un rayo cae sobre un pato de hule amarillo, que no se quita la corbata, dentro de un sello que dice eXtreme OverKill engineering" width="150"></a>

[XGH, CI/CD y XOK](docs/xok.es-419.md): XGH, *eXtreme Go Horse*, es una broma brasileña sobre programar con prisa y sin cuidado. XOK, *eXtreme OverKill engineering*, es nuestra respuesta: hacer de más, a propósito. La página tiene el manifiesto, las historias y la parte que
le sirve a todo el mundo: **lo que basta para la mayoría de los proyectos**. Llévate los patrones, deja el exceso.

## Apoyo y licencia

El proyecto es libre, con la licencia [MIT](LICENSE). Si te sirvió, puedes [patrocinarlo en GitHub](https://github.com/sponsors/nielsencampos). Hecho con [Claude Code](https://claude.com/claude-code).

## ¿Crees que exageramos? Se puede empeorar.

Este proyecto ya tiene dos API, dos bases de datos y un pato con corbata. Si sabes cómo hacerlo todavía más **OverKill**, abre un [issue](../../issues) o manda un pull request: la próxima versión puede llevar tu firma.

Y no hace falta nada grandioso. Corregir una coma, señalar una frase confusa o hacer una pregunta también es contribuir. Si la idea es grande, empieza por un issue, y conversamos antes de que
gastes tu fin de semana. [CONTRIBUTING](CONTRIBUTING.es-419.md) muestra el camino.

*Lo único que no vale es un deploy el viernes por la noche.* 🦆
