# Pasar a la otra base de datos

[English](switch-database.md) · [Português (Brasil)](switch-database.pt-BR.md) · **Español (Latinoamérica)**

`migrate-db` copia todos los datos de PostgreSQL a MySQL, o de MySQL a PostgreSQL: usuarios, refresh
tokens, tokens personales e invitaciones, con los mismos IDs, hashes de contraseña, estados y fechas. Nadie
tiene que iniciar sesión de nuevo ni pedir otro token, siempre que `JWT_SECRET_KEY` siga siendo la misma.

En Kubernetes, lo hace el chart: [estos son los pasos](switch-database-kubernetes.es-419.md).

## Con Docker Compose

Con la API en ejecución, un script hace todo el cambio:

```bash
scripts/switch_database.sh local      # a la otra base de datos, en un contenedor aquí
scripts/switch_database.sh external   # a una que se ejecuta en otro lugar: te pide la URL
```

- **Qué hace:** levanta la base de datos nueva, crea sus tablas y hace todas las verificaciones con la API todavía activa.
  Después dice cuánto tiempo estará detenida la API y pregunta una vez. Si respondes que sí, detiene la API, copia los
  datos, compara cada fila, apunta `.env` a la base de datos nueva e inicia la API en ella.
- **Si algo falla**, o si lo interrumpes, `.env` vuelve a ser el de antes y la API se inicia en la base de datos anterior.
  La única excepción: si alguien ya escribió en la base de datos nueva, se queda en ella, porque volver atrás perdería
  eso.
- **La base de datos anterior solo se lee y nunca se borra.** Al final, el script detiene su contenedor y dice dónde
  están sus datos.
- **La URL** se escribe y no se muestra, o viene de un archivo con `--url-file`. Nunca es un argumento: otros
  usuarios de la máquina podrían verla. Si hay que verificar el certificado del servidor nuevo, define antes la CA en `.env`,
  como en [Una base de datos externa, con Docker](../README.es-419.md#una-base-de-datos-externa-con-docker).
- **Para volver más adelante:** la base de datos anterior todavía tiene los datos de antes, y las filas nunca se mezclan. Por
  eso el script rechaza el cambio y muestra el comando que la borra.
- **Cuánto tarda:** con pocos usuarios, unos 10 segundos sin la API. La copia en sí tardó entre 22 y 40 segundos con
  100.000 usuarios y 360.000 tokens e invitaciones.

## A mano

1. Detén la API, con todas sus réplicas. Lo que escriba después de que empiece la copia se queda atrás.
2. En `.env`, cambia el nombre de la línea `DATABASE_URL` a `SOURCE_DATABASE_URL` y escribe un nuevo `DATABASE_URL`,
   con la base de datos nueva y vacía. Si nunca cambiaste la línea vieja, ella usa el valor de `POSTGRES_PASSWORD`: conserva también esa variable.
3. Crea el esquema, verifica y copia:

   ```bash
   uv run --env-file .env migrate              # el esquema, en la base de datos nueva
   uv run --env-file .env migrate-db --check   # todas las verificaciones, sin escribir nada
   uv run --env-file .env migrate-db           # la copia
   ```

4. Inicia la API, comprueba que funciona y quita `SOURCE_DATABASE_URL` de `.env`: todavía tiene la
   contraseña de la base de datos anterior.

- **Todo o nada:** la copia es una sola transacción y, antes del commit, cada fila se vuelve a leer y se
  compara. La base de datos anterior solo se lee, así que para volver atrás basta con la URL anterior, sin
  lo que se haya escrito en la nueva desde entonces.
- **Ejecutarlo de nuevo:** si la base de datos nueva ya tiene exactamente las mismas filas, no hay nada que
  hacer y el código de salida es 0. Si tiene cualquier otra cosa, la copia se rechaza: las filas nunca se
  mezclan. Basta un inicio de sesión en la base de datos nueva para que eso pase, porque guarda un token.
- **¿Iniciaste la API demasiado pronto?** Con las variables `ADMIN_*` definidas, crea un admin, y la base de
  datos nueva deja de estar vacía. Bórrala, créala de nuevo y vuelve al paso 3.
- **La misma versión:** las dos bases de datos necesitan el esquema de la versión que estás ejecutando. Si la
  anterior está atrasada, ejecuta `migrate` en ella primero.
- **Lo que no cabe:** PostgreSQL no limita el tamaño de un texto y MySQL sí. Un valor demasiado largo se
  rechaza antes de escribir nada, y el error trae la columna y el ID de la fila, nunca el valor. Nada de lo
  que la API acepta es demasiado largo.
- **Códigos de salida**, también con `--check`: 0 cuando las filas se copiaron, se pueden copiar o ya estaban
  allí; 1 cuando la copia se rechazó o falló; 2 para una opción que no existe.
- **Dos bases de datos del mismo tipo:** usa `pg_dump` o `mysqldump`.
