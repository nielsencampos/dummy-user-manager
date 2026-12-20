# Pasar a la otra base de datos en Kubernetes

[English](switch-database-kubernetes.md) · [Português (Brasil)](switch-database-kubernetes.pt-BR.md) · **Español (Latinoamérica)**

Cómo llevar una instalación del chart de Helm de PostgreSQL a MySQL, o de vuelta, con sus datos: usuarios, sesiones, tokens
personales e invitaciones. Nadie tiene que volver a iniciar sesión. Con Docker Compose, usa
[el script](../README.es-419.md#con-docker-compose).

El trabajo lo hace el chart. Mientras `copyFrom.mode` está definido, ejecuta la base de datos vieja junto a la nueva, y un Job que
crea las tablas y copia todo. Las NetworkPolicies solo dejan que ese Job llegue a las dos. La base de datos vieja solo se lee.

La API queda detenida mientras tanto: alrededor de un minuto con pocos usuarios. La copia en sí tardó de 22 a 40 segundos con 100.000 usuarios.

## Antes de empezar

- **La misma versión.** Actualiza primero el chart, con la base de datos que tienes ahora, y solo entonces pasa a la otra.
- **Un respaldo** de la base de datos vieja, como antes de cualquier cambio en ella.
- **Estos comandos como nombres cortos**, para seguir los pasos:

  ```bash
  alias k='kubectl --namespace dummy-user-manager'
  up() {
    helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
      --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait --timeout 20m "$@"
  }
  ```

- **El número de la revisión que funciona ahora**, la última de `helm history dummy-user-manager -n dummy-user-manager`: es el
  camino de vuelta.

## Los pasos

De PostgreSQL a MySQL, las dos en el clúster. Para el sentido contrario, cambia `mysql` por `postgresql` en los pasos 2 y 3, y fíjate bien en lo que borra el paso 4.

1. Detén la API y espera a que sus pods desaparezcan. Lo que escribiera después de empezar la copia se quedaría atrás, así que el chart
   rechaza el paso siguiente hasta entonces:

   ```bash
   up --set replicaCount=0
   k wait --for=delete pod --selector app.kubernetes.io/component=api --timeout=60s
   ```

2. Levanta la base de datos nueva y copia:

   ```bash
   up --set database.engine=mysql --set copyFrom.mode=local --wait-for-jobs
   k logs --selector app.kubernetes.io/component=copy --container migrate-db
   ```

   El log tiene una línea por cada tabla y termina diciendo que cada fila se volvió a leer y se comparó. Su consejo sobre
   `.env` es para Docker.

   **Si este paso termina en un error, vuelve atrás** ([más abajo](#si-algo-sale-mal)) y empieza de nuevo, aunque el Job termine bien un poco
   después. Después de un upgrade que falló, Helm usa los valores de antes, con la base de datos vieja.

3. Levanta la API con la base de datos nueva y el número de réplicas que tenías:

   ```bash
   up --set copyFrom.mode= --set replicaCount=2 --set database.engine=mysql
   ```

   La base de datos nueva aparece otra vez a propósito: el chart se niega a levantar la API con la otra.

4. Inicia sesión y revisa. La base de datos vieja ya no se ejecuta, pero su volumen y su Secret siguen ahí. Cuando tengas la certeza de que
   no los vas a necesitar, puedes borrarlos, y de eso no hay vuelta atrás.

   Antes, mira qué base de datos usa la API. Este comando tiene que mostrar la **nueva**, `engine: mysql`, o `engine: postgresql` en el sentido contrario:

   ```bash
   helm get values dummy-user-manager --namespace dummy-user-manager --all | grep engine:
   ```

   Después, borra la **vieja**, solo con las dos líneas de tu sentido:

   ```bash
   # De PostgreSQL a MySQL: la vieja es PostgreSQL
   k delete pvc data-dummy-user-manager-postgres-0
   k delete secret dummy-user-manager-postgres

   # De MySQL a PostgreSQL: la vieja es MySQL
   k delete pvc data-dummy-user-manager-mysql-0
   k delete secret dummy-user-manager-mysql
   ```

## Cuando una de ellas está fuera del clúster

Los pasos son los mismos. Cambia el segundo, y el tercero repite sus valores de `database` y `externalDatabase`. Antes, crea los Secrets con la URL y la CA de la base de datos externa, como en
[Base de datos externa](../README.es-419.md#base-de-datos-externa-databasemodeexternal).

| De | A | Qué define el paso 2 |
|---|---|---|
| En el clúster | Externa | `copyFrom.mode=local`, con `database.engine`, `database.mode=external` y el `externalDatabase` de la nueva |
| Externa | En el clúster | `copyFrom.mode=external` y el resto de `copyFrom`, con `database.engine` y `database.mode=local` |
| Externa | Externa | `copyFrom.mode=external` y el resto de `copyFrom`, con `database.engine` y el `externalDatabase` de la nueva |

`copyFrom` tiene las mismas claves que `externalDatabase`: `existingSecret`, `tls.existingSecret` y `cidrs`. Usa otros nombres para los
Secrets de la base de datos nueva, para que los viejos queden como están.

De PostgreSQL en el clúster a un MySQL externo, por ejemplo:

```bash
up --set copyFrom.mode=local --set database.engine=mysql --set database.mode=external \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.0/24}' --wait-for-jobs
```

## Si algo sale mal

Hasta el paso 3 no se perdió nada, pase lo que pase: vuelve a la revisión que funcionaba, y la API arranca con la base de datos
vieja, que solo se leyó.

```bash
helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
```

Después del paso 3, las personas ya escriben en la base de datos nueva, y la vieja no tiene lo que escribieron. Para volver desde ahí, haz el cambio en el
sentido contrario.

| Lo que ves | Lo que es |
|---|---|
| `copyFrom needs the API stopped` | Faltó el paso 1, o un pod todavía está terminando: espéralo |
| `the Job ... has not copied the data` | El paso 3 llegó demasiado pronto, o la copia falló: su log dice cuál de las dos cosas. Si el Job quedó de otro cambio, el mensaje trae el comando que lo borra |
| `the Job ... copied to ..., and database.engine is ...` | El paso 3 levantaría la API con la base de datos vieja: indica otra vez la nueva, con todos sus valores |
| `The destination is not empty` en el log | La base de datos nueva tiene otras filas, muchas veces de un cambio anterior. Las filas nunca se mezclan: haz el rollback, borra ese volumen (paso 4) y empieza de nuevo |
| `database.engine=... would start on an empty database` | Faltó `copyFrom.mode` en el paso 2 |
| `the URL in the Secret ... is not of ...` | `database.engine` dice una base de datos y la URL dice otra |
| El Job espera y después no logra conectarse | La base de datos externa: su dirección no está en `cidrs`, o su firewall no deja entrar al clúster |

Con Argo CD, que renderiza sin un clúster, el chart no ve lo que está en ejecución, así que no puede rechazar un paso
dado demasiado pronto: asegúrate de que cada uno terminó antes del siguiente.
