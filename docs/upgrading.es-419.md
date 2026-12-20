# Actualizar

[English](upgrading.md) · [Português (Brasil)](upgrading.pt-BR.md) · **Español (Latinoamérica)**

Cómo traer una instalación anterior a la 4.0.1, con sus datos, y cómo volver. Haz antes un respaldo de la base de datos, como en cualquier actualización.

- [Desde 4.0.0](#desde-400): el mismo comando, y nada que deshacer para volver
- [Desde 3.x, con Docker](#desde-3x-con-docker) · [Desde 3.x, con Helm](#desde-3x-con-helm): un comando, y nada cambia en tu configuración
- [Desde 2.x](#desde-2x) · [Desde los manifiestos sueltos (`k8s/`)](#desde-los-manifiestos-sueltos-k8s): algunos pasos más

## Desde 4.0.0

Nada cambia en tu configuración, en tus valores ni en el esquema: no hay migración. Con Docker, el mismo comando que
[desde 3.x](#desde-3x-con-docker), y la API queda detenida unos 10 segundos. Con Helm, los pods de la API se reemplazan de a uno y
nadie lo nota:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **Algunos usuarios quizás tengan que iniciar sesión otra vez, una sola vez.** La 4.0.0 marcaba un refresh token terminado por un
  logout, una contraseña nueva, una inactivación o un refresh rechazado igual que uno que un refresh intercambió, y nada los distingue.
  Así que cuando un dispositivo viejo envía uno de esos, en un refresh o en un logout, la 4.0.1 lo toma por una copia robada y borra
  todos los refresh tokens de ese usuario. Pasa una vez por usuario, porque no queda nada con qué repetirlo, y solo mientras existan
  esas filas: una contraseña nueva, o su vencimiento y el siguiente login, las borra. Durante una actualización gradual, los pods de la 4.0.0
  todavía marcan algunas.
- **Un cliente que envía contraseñas actuales equivocadas ahora puede bloquear la cuenta.** Una contraseña actual equivocada en
  un cambio de contraseña cuenta para el bloqueo, junto con las contraseñas equivocadas en el login.
- **Volver a la 4.0.0:** no hay nada que deshacer en la base de datos. Con Docker, `git checkout v4.0.0` y el mismo comando; con
  Helm, `helm rollback` a la revisión con la 4.0.0. Un número de 1.000.000 o más en `config`, pasado con `-f`, impide que arranque la
  API del chart de la 4.0.0: escríbelo entre comillas.

## Desde 3.x, con Docker

Nada cambia en `.env`: sin ninguna de las variables nuevas, sigue siendo la API en Python con PostgreSQL y el mismo
volumen. Descarga el código nuevo y ejecuta el mismo comando:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Los usuarios, las contraseñas y las sesiones siguen como estaban. La API queda detenida unos 10 segundos. Después puedes
elegir la API en Go o MySQL, como en [Elige tu combinación](../README.es-419.md#elige-tu-combinación).

- **Revisa `BREACHED_PASSWORD_CHECK` y `LOG_LEVEL` en tu `.env`.** En 3.x, Compose ignoraba los dos, y ahora los obedece. Si el tuyo dice `off` o `warn`, la verificación de contraseñas filtradas
  queda desactivada, o solo avisa: asegúrate de que es lo que quieres. Sin esa línea, sigue activada.
- **Si `migrate` se detiene** porque una tabla está en uso, termina la transacción que alguien dejó abierta en la base de
  datos y ejecuta el comando de nuevo. No se cambió nada.
- **Qué hay de nuevo para quien llama a la API:** un cuerpo de más de 16 KiB se rechaza con un 413, y los encabezados de más
  de unos 16 KiB, con un 400. El log ya no tiene una línea por cada solicitud. Una contraseña actual equivocada en un
  cambio de contraseña cuenta para el bloqueo.
- **El servidor MCP** ya no inicia sesión con un email y una contraseña: crea un [token personal](api-reference.es-419.md#tokens-personales) y
  define `DUM_API_TOKEN` en la configuración del host.
- **Algunos usuarios quizás tengan que iniciar sesión otra vez, una sola vez:** la 3.x marcaba los refresh tokens que
  terminaba, como [lo hacía la 4.0.0](#desde-400).
- **Para volver a 3.x:** si pasaste a MySQL, vuelve antes a PostgreSQL. La versión anterior no conoce las tablas nuevas, así
  que deshazlas todavía con el código nuevo. Esto borra los tokens personales y las invitaciones. Un usuario sin contraseña se queda con una que nadie
  conoce, hasta que un admin defina otra:

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml stop api
  docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate \
    python -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  git checkout v3.0.0
  docker compose --env-file .env -f docker/docker-compose.yml up --build
  ```

## Desde 3.x, con Helm

Tus values quedan como están: sin ninguno de los nuevos, sigue siendo la API en Python con PostgreSQL. Requiere Helm
3.14 o posterior:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

Los usuarios, las contraseñas, las sesiones, los Secrets generados y el volumen de PostgreSQL siguen como estaban. Después
puedes elegir la API en Go, MySQL o el servidor MCP, como en
[Las opciones en Kubernetes](../README.es-419.md#las-opciones-en-kubernetes).

- **Cuánto tarda:** unos 35 segundos en un clúster de prueba. Con PostgreSQL en el clúster, su pod se reinicia una vez, y durante
  unos 7 de esos segundos nadie puede iniciar sesión ni ser consultado. Además, los pods de 3.x rechazan algunas solicitudes mientras se van. Las
  actualizaciones siguientes no hacen ninguna de las dos cosas: la base de datos solo se reinicia por una imagen nueva suya.
- **No uses `--reuse-values`:** deja afuera los values que 3.x no tenía, y el chart lo avisa y se detiene.
- **Si un pod se queda en `Init:Error`**, lo más probable es que una tabla esté en uso: termina la transacción que alguien dejó abierta en
  la base de datos, y el pod lo intenta de nuevo por su cuenta. El log de su contenedor `migrate` tiene el motivo, y los pods viejos
  siguen respondiendo.
- **Hasta que todos los pods sean nuevos**, no crees usuarios sin contraseña: un pod de 3.x no sabe qué es eso.
- **Lo nuevo para quien llama a la API, y para el servidor MCP**, es lo mismo que
  [con Docker](#desde-3x-con-docker).
- **Para volver a 3.x** hay un paso antes de `helm rollback`, que por sí solo nunca termina: la versión anterior no conoce las tablas
  nuevas, sus pods se quedan en `Init:Error` y los nuevos siguen respondiendo. (¿Ya lo ejecutaste? Los pasos de abajo todavía funcionan, en un pod que esté `Running`.) Si pasaste a MySQL, vuelve antes, y si
  elegiste Go, vuelve a Python. Después deshaz las tablas, lo que borra los tokens personales y las invitaciones, y haz el
  rollback enseguida. La API queda detenida unos 20 segundos:

  ```bash
  kubectl -n dummy-user-manager exec deploy/dummy-user-manager -c api -- /app/.venv/bin/python \
    -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  helm history dummy-user-manager --namespace dummy-user-manager    # la última revisión con 3.x
  helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
  ```

## Desde 2.x

La versión 3.0.0 reemplaza DuckDB por PostgreSQL. Nada se migra solo:

1. **Configuración:** `DB_PATH` ya no existe; define `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). En Kubernetes, el chart de Helm la construye
   (base de datos en el clúster) o la lee de un Secret (base de datos externa): consulta
   [Ejecutar en Kubernetes](../README.es-419.md#ejecutar-en-kubernetes).
2. **Esquema:** la API ya no crea tablas al arrancar. Ejecuta `uv run --env-file .env migrate` (Alembic) antes de
   levantarla y después de cada actualización; Compose y el init container de Kubernetes lo hacen
   por ti.
3. **Datos:** copia los usuarios y los refresh tokens de tu archivo DuckDB, una sola vez, a la base
   de datos ya migrada. Se conservan los IDs, los hashes de las contraseñas y las sesiones, y
   ejecutarlo de nuevo no duplica nada:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   En Kubernetes, 2.0.0 guardaba el archivo DuckDB en un directorio `hostPath` del nodo
   (`<LOCAL_PATH>/data`): cópialo desde ahí, o con `kubectl cp` desde el pod viejo, antes de borrar
   el deployment viejo. Luego ejecuta el comando en tu máquina, con un port-forward a PostgreSQL.
4. **Red:** 2.0.0 no tenía ninguna NetworkPolicy; el chart crea una para la API y otra para
   PostgreSQL. Solo el puerto 8000 de la API recibe tráfico, y la API solo llega a la base de datos,
   al DNS y al HTTPS público (la verificación de contraseñas filtradas).
5. **Tags de la imagen:** el CI ya no publica `latest`; fija una versión (`:4.0.1`).
6. **Kubernetes:** los manifiestos de `k8s/` se convirtieron en un chart de Helm; consulta
   [Desde los manifiestos sueltos](#desde-los-manifiestos-sueltos-k8s).

## Desde los manifiestos sueltos (`k8s/`)

`helm install` no adopta objetos creados con `kubectl apply`, y los selectores de labels cambiaron (a
los labels estándar `app.kubernetes.io/*`), así que primero se van los objetos viejos. Los datos y
los secretos se quedan: el StatefulSet del chart, con el release llamado `dummy-user-manager`, usa el
mismo volumen `data-dummy-user-manager-postgres-0`.

```bash
# Todo menos los Secrets y el volumen de PostgreSQL (un StatefulSet no borra sus claims)
kubectl -n dummy-user-manager delete --ignore-not-found deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# El mismo nombre de release y los Secrets viejos: misma contraseña, misma clave JWT (a nadie se le
# cierra la sesión). El chart arma DATABASE_URL por su cuenta; la del Secret viejo no se usa.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/nielsencampos/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

La API queda fuera de servicio entre el borrado y el rollout. El namespace conserva sus labels; si
todavía no tiene los de Pod Security, agrégalos (consulta
[Ejecutar en Kubernetes](../README.es-419.md#ejecutar-en-kubernetes)).

Si vienes directo de 2.0.0, todavía no existe el Secret de PostgreSQL: omite las dos líneas de
`postgresql.auth`, y el chart genera la contraseña. Antes de eso, copia el archivo DuckDB hacia
afuera, como en [Desde 2.x](#desde-2x).
