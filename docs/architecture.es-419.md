# Arquitectura

[English](architecture.md) · [Português (Brasil)](architecture.pt-BR.md) · **Español (Latinoamérica)**

Cómo está armado el proyecto y, sobre todo, por qué. Es para quien va a cambiar el código, copiar una idea de aquí o decidir
que no la necesita.

¿Acabas de llegar? Primero [sigue un login](tree.es-419.md#sigue-un-login) por los archivos: toma diez minutos, y el resto de esta página se lee mejor después.

La documentación se lee aquí y en un sitio con búsqueda, hecho con estos mismos archivos ([decisión 14](adr/0014-a-site-that-reads-the-texts-where-they-are.es-419.md)).

- [Objetivos y límites](#objetivos-y-límites) · [La vista general](#la-vista-general) · [Las capas](#las-capas)
- [Qué pasa en una solicitud](#qué-pasa-en-una-solicitud): login, refresh, cambio de contraseña, una llamada a una tool de MCP
- [Dos bases de datos](#dos-bases-de-datos) · [Dos solicitudes al mismo tiempo](#dos-solicitudes-al-mismo-tiempo) · [Migraciones](#migraciones)
- [Seguridad](#seguridad) · [Dónde se ejecuta](#dónde-se-ejecuta) · [El camino a la base de datos](#el-camino-a-la-base-de-datos)
- [Cómo sabemos que las dos API son iguales](#cómo-sabemos-que-las-dos-api-son-iguales) · [Límites conocidos](#límites-conocidos)

## Objetivos y límites

El tema es pequeño a propósito: personas, sus contraseñas y dos roles. Lo que el proyecto muestra es todo lo que hay alrededor. Por
eso los objetivos hablan de comportamiento y no de funcionalidades:

1. **Las mismas respuestas, instales lo que instales.** Eliges la API (Python o Go), la base de datos (PostgreSQL o MySQL) y dónde se
   ejecuta la base. Quien llama no puede distinguir una combinación de otra.
2. **Correcto aunque dos solicitudes lleguen juntas.** La API se ejecuta en varias copias (réplicas), así que ninguna regla puede depender de la memoria de una sola.
3. **Seguro por defecto.** A quien olvida configurar algo le queda la versión cerrada, no la abierta.
4. **Fácil de leer.** Una sola manera de hacer cada cosa, pocas capas, SQL a la vista.

No es un framework ni un producto con soporte. No tiene frontend, registro público, envío de correos ni microservicios. Los
motivos están en las [decisiones](adr/README.es-419.md), y la pregunta de si necesitas algo de esto es el tema de [XOK](xok.es-419.md).

## La vista general

Estos diagramas siguen el [modelo C4](https://c4model.com/), que dibuja un sistema como un mapa: primero de lejos, después más de cerca. De
lejos hay personas y programas de un lado, y un servicio de afuera del otro.

```mermaid
flowchart LR
    admin(["Admin<br/>administra a todos los usuarios"])
    user(["Usuario<br/>edita su propio perfil"])
    host["Host de IA, como Claude Code<br/>actúa por una persona"]
    dum["<b>Dummy User Manager</b><br/>usuarios, contraseñas, roles y tokens"]
    hibp["Pwned Passwords<br/>sabe qué contraseñas se filtraron"]

    admin -->|"HTTPS"| dum
    user -->|"HTTPS"| dum
    host -->|"MCP, con un token personal"| dum
    dum -->|"5 caracteres de un hash SHA-1"| hibp
```

Un paso más cerca están las partes que se ejecutan. Solo una API funciona a la vez, salvo el minuto en que un deploy cambia una por la otra.

```mermaid
flowchart LR
    client(["Navegador, curl o un programa"])
    host["Host de IA"]

    subgraph dum ["Dummy User Manager"]
        mcp["Servidor MCP, opcional<br/>Python"]
        subgraph api ["La API: elige una"]
            python["Python<br/>FastAPI"]
            go["Go<br/>net/http"]
        end
        migrate["migrate<br/>se ejecuta una vez y termina<br/>Python, Alembic"]
        db[("PostgreSQL o MySQL<br/>4 tablas")]
    end

    hibp["Pwned Passwords"]

    client -->|"JSON por HTTP"| api
    host -->|"MCP"| mcp
    mcp -->|"JSON por HTTP"| api
    api -->|"SQL"| db
    migrate -->|"crea y cambia las tablas"| db
    api -->|"HTTPS"| hibp
```

- **La API** tiene todas las reglas. Es la única parte que responde por ellas.
- **El servidor MCP** permite que un asistente de IA use la API ([MCP](https://modelcontextprotocol.io) es el protocolo para eso). Es un cliente como cualquier
  otro: nunca toca la base de datos, así que no puede saltarse una regla ([decisión 8](adr/0008-mcp-server-is-a-client.es-419.md)).
- **`migrate`** es el único que crea o cambia tablas, elijas la API que elijas ([decisión 3](adr/0003-one-owner-for-the-schema.es-419.md)).

## Las capas

Por dentro, las dos API tienen las mismas capas, y cada una solo habla con su vecina:

```mermaid
flowchart TB
    request(["Solicitud HTTP"]) --> middleware["<b>Middleware</b><br/>encabezados de seguridad, tamaño del cuerpo, errores inesperados"]
    middleware --> routes["<b>Rutas</b><br/>quién puede llamar, qué entró, qué estado sale"]
    routes --> services["<b>Services</b><br/>las reglas de negocio"]
    services --> repositories["<b>Repositories</b><br/>el SQL"]
    services --> clients["<b>Clients</b><br/>llamadas a otros servicios"]
    repositories --> engines["<b>Engines</b><br/>lo que cambia entre las bases de datos"]
    engines --> db[("Base de datos")]
```

| Capa | Python, en `src/dummy_user_manager/` | Go, en `go/internal/` | Lo que nunca va ahí |
|---|---|---|---|
| Middleware | [`api/middleware.py`](../src/dummy_user_manager/api/middleware.py) | [`api/middleware.go`](../go/internal/api/middleware.go) | Nada sobre usuarios |
| Rutas | [`api/routes/`](../src/dummy_user_manager/api/routes), [`api/dependencies.py`](../src/dummy_user_manager/api/dependencies.py) | [`api/routes.go`](../go/internal/api/routes.go), [`api/api.go`](../go/internal/api/api.go) | SQL y reglas de negocio |
| Lo que entra | [`schemas/`](../src/dummy_user_manager/schemas) | [`api/schemas.go`](../go/internal/api/schemas.go), [`api/validation.go`](../go/internal/api/validation.go) | Nada que necesite la base de datos |
| Services | [`services/`](../src/dummy_user_manager/services) | [`service/`](../go/internal/service) | Códigos de estado HTTP y SQL |
| Clients | [`clients/`](../src/dummy_user_manager/clients) | [`client/`](../go/internal/client) | Reglas de negocio |
| Repositories | [`repositories/`](../src/dummy_user_manager/repositories) | [`repository/`](../go/internal/repository) | HTTP, hash de contraseñas, reglas |
| Engines | [`db/engines/`](../src/dummy_user_manager/db/engines) | [`repository/engine.go`](../go/internal/repository/engine.go) y un archivo por base de datos | Consultas que las dos comparten |

¿Para qué, en algo tan pequeño? Porque cada capa responde una pregunta, y así sabes dónde buscar. Un código de estado equivocado está en las
rutas. Un usuario que debía borrarse y sigue ahí está en los services. Y la prueba de una regla no necesita HTTP.

Las dos API solo difieren donde difieren sus lenguajes:

- **Quién puede llamar a una ruta.** En Python es el tipo de un parámetro (`CurrentUser`, `AdminUser`). En Go es una columna de la tabla de rutas. En las dos,
  **una ruta que no dice nada queda cerrada para los tokens personales**: para abrirla, alguien tiene que escribirlo.
- **La transacción.** En Python, el objeto `Database` guarda la conexión actual, una por hilo. En Go, la transacción es un valor (`tx`) que la
  función recibe, y así se ve en el código qué participa en ella.
- **Los errores.** Python lanza excepciones, y las rutas las convierten en códigos de estado. Go los devuelve como valores, y las rutas hacen lo mismo.

La única llamada que la API hace a internet, a Pwned Passwords, está aislada en `clients/`, así que las pruebas ponen uno de mentira en su lugar y no necesitan red.

Qué son las tablas y las columnas está en el [modelo de datos](data-model.es-419.md), que una prueba compara con la base de datos real.

## Qué pasa en una solicitud

Antes de la ruta, toda solicitud pasa por las mismas verificaciones, en el mismo orden, que está en el [contrato](contract.md#order-of-the-checks) (en inglés).

### Un login

La contraseña se guarda como un hash [bcrypt](https://en.wikipedia.org/wiki/Bcrypt): un cálculo lento a propósito, de unos 200 milisegundos, para que adivinar salga caro. Ese paso
lento le da forma a todo lo demás.

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant D as Base de datos

    C->>S: POST /auth/token (correo, contraseña)
    S->>D: lee al usuario por su correo
    Note over S: compara con bcrypt<br/>sin usar una conexión
    alt contraseña incorrecta, o usuario que no existe
        S->>D: cuenta el fallo
        opt la cuenta llegó al límite
            S->>D: bloquea las filas de los admins y la del usuario, y le cierra el acceso,<br/>salvo que sea el último admin que puede entrar
        end
        S-->>C: 401, siempre igual
    else contraseña correcta
        S->>D: abre la transacción y bloquea la fila del usuario
        Note over S: ¿sigue el mismo hash?<br/>¿ni bloqueado ni inactivo?
        S->>D: pone la cuenta en cero, guarda<br/>el hash del refresh token, commit
        S-->>C: 200, un access token y un refresh token
    end
```

- **Un correo desconocido también ejecuta bcrypt**, contra un hash que no es de nadie. Si no, una respuesta rápida diría "aquí nadie tiene ese correo".
- **Ninguna conexión espera a bcrypt.** Cada copia de la API tiene 10 conexiones. Ocupadas 200 milisegundos cada una, se acabarían con 50 logins por segundo.
- **Por eso se lee al usuario dos veces.** Entre la primera lectura y el bloqueo de la fila, alguien pudo cambiar la contraseña o bloquear al usuario. Decide la segunda
  mirada, con la fila bloqueada.
- **El estado solo se le dice a quien sabe la contraseña.** Decirle "usuario bloqueado" a cualquier otra persona confirmaría que la cuenta existe.

### Un refresh

El login entrega dos tokens. El **access token** va en cada solicitud y dura 15 minutos. El **refresh token** dura 7 días (puedes cambiar los dos) y
hace una sola cosa: se cambia por un par nuevo, una vez. Si aparece de nuevo, alguien tiene una copia.

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant D as Base de datos
    actor T as Ladrón, con una copia

    C->>S: POST /auth/refresh (token 1)
    S->>D: bloquea la fila del dueño y revoca el token 1
    T->>S: POST /auth/refresh (token 1)
    Note over S,D: la segunda solicitud espera el bloqueo
    S->>D: guarda el token 2, commit
    S-->>C: 200, token 2
    S->>D: el token 1 ya se usó:<br/>borra todos los de este usuario
    S-->>T: 401
    Note over C,T: el token 2 tampoco funciona ya. Los dos tienen que hacer login,<br/>y solo uno de ellos sabe la contraseña
```

El bloqueo dura hasta que el token 2 está guardado. Sin él, la solicitud del ladrón podría borrar todo un instante *antes* de que el token 2 existiera, y
ese token sobreviviría. Consulta la [decisión 6](adr/0006-short-access-tokens-and-stored-refresh-tokens.es-419.md).

Un logout con el token 1, una vez que se cambió, también es una reutilización, bajo el mismo lock. Si no, el ladrón cambiaría la copia
primero, el cliente haría logout con el token 1 y lo olvidaría, y el token 2 seguiría para siempre, sin que nadie se diera cuenta.

### Un cambio de contraseña

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant S as API
    participant P as Pwned Passwords
    participant D as Base de datos

    C->>S: PUT /users/me/password (actual, nueva)
    S->>D: ¿de quién es el access token?
    Note over S: compara la contraseña<br/>actual con bcrypt
    alt contraseña actual incorrecta
        S->>D: cuenta el fallo y cierra el acceso en el límite, como en el login
        S-->>C: 400, siempre igual
    else contraseña actual correcta
        S->>P: primeros 5 caracteres<br/>del SHA-1 de la nueva
        P-->>S: cada hash filtrado que empieza así
        Note over S: busca el resto aquí,<br/>después hace el hash de la nueva
        S->>D: abre la transacción y bloquea la fila del usuario
        Note over S: ¿sigue el mismo hash de antes?<br/>¿ni bloqueado ni inactivo?
        S->>D: pone la cuenta en cero, guarda el hash,<br/>borra los refresh tokens, commit
        S-->>C: 204
    end
```

- **Una contraseña actual incorrecta cuenta como un login fallido.** Si no, quien robara un access token podría adivinar la contraseña hasta que el
  token expirara. La solicitud que bloquea la cuenta todavía recibe el `400`, y la siguiente, con el mismo token, recibe `403`.

- **La contraseña nunca sale de aquí.** Solo salen 5 caracteres de su SHA-1, que miles y miles de contraseñas tienen en común.
- **Todo o nada.** El hash nuevo y el fin de las sesiones anteriores son una sola transacción. Una contraseña nueva con las sesiones viejas todavía vivas sería una falsa sensación de seguridad.
- **Borrados, y no marcados como usados.** Un celular que vuelve con un token de antes del cambio solo recibe un rechazo. Si eso pareciera una copia, la sesión nueva también terminaría.
- **Si Pwned Passwords no responde**, la contraseña se acepta, con una advertencia en el log ([decisión 10](adr/0010-the-breach-check-fails-open.es-419.md)).

### Una llamada a una tool de MCP

Una persona le pide a su asistente de IA que inactive a un usuario. El modelo decide llamar a una tool, pero **quien decide si ocurre no es el modelo**.

```mermaid
sequenceDiagram
    autonumber
    actor P as Persona
    participant H as Host de IA (el modelo)
    participant M as Servidor MCP
    participant A as API

    P->>H: "Inactiva a María"
    H->>M: inactivate_user (el ID de ella)
    M->>A: GET /users/{id}, con el token personal
    A-->>M: María, activa
    M-->>H: una pregunta para la persona
    H->>P: ¿Inactivar a este usuario?<br/>Nombre, correo, rol y estado
    P->>H: Aceptar
    H->>M: la respuesta
    M->>A: GET /users/{id} otra vez
    Note over M: ¿sigue como la<br/>vio la persona?
    M->>A: PATCH /users/{id}/inactivate
    A-->>M: hecho: la API revisó el token,<br/>el rol y el último admin
    M-->>H: María, inactiva
```

Ninguna tool tiene un argumento que signifique "la persona ya dijo que sí". Si el host no puede mostrar la pregunta, la tool se niega. Y ninguna tool muestra una contraseña,
una invitación o un token, así que el modelo nunca tiene uno en sus manos ([decisión 7](adr/0007-a-program-never-holds-a-login.es-419.md)).

## Dos bases de datos

El esquema de `DATABASE_URL` (`postgresql://` o `mysql://`) elige la base de datos. No hay una segunda configuración que pueda contradecirla.

Las consultas se escriben una sola vez, para las dos. Lo que no se puede compartir está detrás de una interfaz, con un archivo pequeño por base de datos: las **engines**
([decisión 2](adr/0002-one-sql-for-two-databases.es-419.md)). Las diferencias que más trabajo dieron no están en la sintaxis:

| | PostgreSQL | MySQL | Qué hacemos |
|---|---|---|---|
| Leer después de esperar un bloqueo | Ve la fila nueva | Por defecto, todavía puede ver la vieja | `READ COMMITTED` en cada conexión de las dos, sea cual sea el valor del servidor |
| Bloquear la fila de un usuario | `FOR NO KEY UPDATE` | `FOR UPDATE` | Las dos detienen a quien quiere escribir. La de MySQL también detiene un token nuevo de ese usuario |
| Buscar los admins para bloquear sus filas | Bloquea las filas que devuelve | Bloquea todas las filas que lee | Un índice en `role`, solo en MySQL. Sin él, bloquear a los admins esperaría a cualquier login |
| Cambiar una tabla | Se puede deshacer | Es definitivo al instante | En MySQL, cada migración puede ejecutarse otra vez después de quedar a medias |
| `José` y `jose` | Distintos | Iguales, por defecto | Una collation que los distingue, como en PostgreSQL |
| Las minúsculas | Dependen del locale | Tienen sus propias reglas | Quien pasa la búsqueda a minúsculas es la API, no la base de datos |
| Un texto demasiado largo | Sin límite | Un límite por columna | En las columnas cabe todo lo que la API acepta |

Poder elegir tiene un precio, y estas filas son parte de él. La mayoría de los proyectos debería elegir una base de datos y ser feliz.

Para cambiar después, con los datos: [el script para Compose](../README.es-419.md#con-docker-compose) y
[los pasos para Kubernetes](switch-database-kubernetes.es-419.md). Por qué la API se detiene mientras tanto está en la [decisión 11](adr/0011-changing-databases-stops-the-api.es-419.md).

## Dos solicitudes al mismo tiempo

Con varias copias de la API, dos solicitudes sobre el mismo usuario pueden ejecutarse en dos máquinas. Una verificación en el código ("¿hay otro admin? Sí, sigue") no
sirve: las dos pueden verificar antes de que alguna escriba. Por eso **toda condición de carrera la resuelve la base de datos**, el único lugar que todas las copias comparten
([decisión 4](adr/0004-races-are-settled-in-the-database.es-419.md)).

| Qué podría salir mal | Qué lo impide |
|---|---|
| Dos usuarios con el mismo correo | Un índice único. El código no verifica antes: intenta, y el índice dice que no |
| Dos admins se eliminan entre sí, y no queda nadie | Los dos bloquean las filas de todos los admins que pueden entrar, siempre en el mismo orden. El segundo espera, mira otra vez y recibe un 409 |
| Un login con la contraseña vieja, mientras se está cambiando | Los dos bloquean la fila del usuario, y el login compara el hash otra vez |
| Un refresh token usado dos veces | El bloqueo de la fila del dueño, y un `UPDATE` que solo funciona en un token que todavía sirve |
| Varias contraseñas incorrectas al mismo tiempo, para contar como una | La cuenta se hace en el propio `UPDATE` |
| Dos personas usan la misma invitación | El bloqueo de la fila del usuario. Quien llega primero borra la invitación |
| Más de 20 tokens personales | El bloqueo de la fila del dueño, antes de contar |

Tres reglas lo sostienen:

1. **Los bloqueos tienen un orden:** los admins que pueden entrar, por ID, y después la fila del usuario. Dos solicitudes que bloquean lo mismo en orden
   contrario se esperan una a la otra para siempre, lo que se llama deadlock.
2. **Una transacción es una función que puede ejecutarse otra vez.** Si la base de datos termina una por un deadlock, empieza de nuevo, hasta 3 intentos. Por eso
   no hace nada fuera de la base de datos: ni correos, ni HTTP, ni un log de algo ya hecho.
3. **Nada lento adentro.** bcrypt y la llamada a Pwned Passwords van antes de la transacción.

Y cada bloqueo tiene una prueba que **falla cuando se quita**. Los quitamos uno por uno para estar seguros: en MySQL, algunas pruebas seguían pasando,
porque los bloqueos de la propia base de datos escondían el que faltaba. Esas pruebas se escribieron de nuevo.

## Migraciones

Una migración es un pequeño programa que lleva las tablas de una versión a la siguiente. Las ejecuta Alembic, con SQL escrito por nosotros.

- **Antes de la API, y nunca por ella.** En Kubernetes, `migrate` se ejecuta en un init container, uno que tiene que terminar antes de que empiece el principal del pod. En Compose, es un
  servicio que se ejecuta una vez. La API solo mira las tablas, y la de Go se niega a arrancar si faltan o son viejas.
- **Una a la vez.** Dos copias que arrancan juntas se turnan, con un bloqueo en la base de datos.
- **Solo agregar.** Durante un deploy, la versión anterior sigue funcionando sobre las tablas nuevas. Así que una columna nace en una versión, y solo una versión posterior puede quitar lo que reemplazó.
- **Como máximo 10 segundos detrás de una tabla en uso.** Mientras una migración espera, todas las solicitudes esperan detrás de ella. Después se detiene, con un mensaje que dice qué buscar.

Para volver a una versión anterior, primero tienen que volver las tablas, con la imagen de la versión nueva: la anterior no conoce las migraciones nuevas. Los pasos están en
Actualizar, [con Docker](upgrading.es-419.md#desde-3x-con-docker) y [con Helm](upgrading.es-419.md#desde-3x-con-helm).

## Seguridad

El README tiene la lista de [lo que se hace](../README.es-419.md#seguridad) y de lo que le toca al ingress, la puerta del clúster. Las ideas detrás de esa lista:

- **Da por hecho que algo se va a filtrar.** Los tokens y las invitaciones se guardan como hash, así que una copia de la base de datos no abre ninguna sesión. Un access token muere en 15 minutos. Un token personal
  se puede revocar, y no puede crear otro ni definir una contraseña.
- **Di poco.** Una sola respuesta para cada login incorrecto, y una sola para cada token malo. El motivo va al log, y ningún secreto va con él.
- **Verifica otra vez.** El usuario se lee en cada solicitud, así que un bloqueo o una inactivación vale al instante, y no cuando el token expire.
- **Nunca dejes al dueño afuera.** Cinco contraseñas incorrectas bloquean una cuenta, menos la del último admin que puede entrar. Si no, cualquiera que supiera su correo
  podría cerrar el sistema ([decisión 5](adr/0005-the-last-admin-is-never-blocked.es-419.md)).
- **La red también está cerrada.** Cada pod solo llega a lo que necesita, y un script lo demuestra: intenta lo que debería fallar, después borra las políticas y ve que
  funciona ([decisión 12](adr/0012-one-database-pod-and-tested-policies.es-419.md)).
- **Nada cambia solo.** Imágenes por digest, actions por commit, herramientas por versión exacta.
- **Nadie esquiva las verificaciones.** Ni el dueño del repositorio hace merge con una en rojo ([decisión 13](adr/0013-nobody-bypasses-the-main-branch.es-419.md)).

## Dónde se ejecuta

### Una máquina, con Compose

```mermaid
flowchart LR
    you(["Tú"])
    subgraph machine ["Tu máquina"]
        subgraph compose ["Docker Compose"]
            api["api<br/>Python o Go<br/>puerto 8000"]
            migrate["migrate<br/>va primero y termina"]
            mcp["mcp, opcional<br/>puerto 8001, solo esta máquina"]
            db[("postgres o mysql<br/>solo esta máquina")]
            volume[/"volumen con los datos"/]
        end
    end
    external[("o una base de datos<br/>en otro lugar")]

    you --> api
    you --> mcp
    mcp --> api
    migrate --> db
    api --> db
    db --- volume
    api -.-> external
```

Tres líneas en `.env` eligen las partes, y un comando las levanta: consulta [Ejecutar con Docker](../README.es-419.md#ejecutar-con-docker). El orden es fijo:
la base de datos responde, `migrate` termina bien, y solo entonces arranca la API.

### Un clúster, con la base de datos adentro

```mermaid
flowchart TB
    people(["Personas y programas"])
    ingress["Ingress, a tu cargo<br/>HTTPS y límite de solicitudes"]

    subgraph ns ["Namespace, con Pod Security: restricted"]
        service["Service"]
        subgraph pods ["Dos pods de la API"]
            init["init container: migrate"]
            api["API, Python o Go"]
            init -.->|"después"| api
        end
        mcp["Servidor MCP, opcional<br/>dos pods"]
        db[("PostgreSQL o MySQL<br/>un pod, un volumen")]
        secrets[/"Secrets: la clave de firma,<br/>la contraseña de la base"/]
    end
    hibp["Pwned Passwords"]

    people --> ingress
    ingress --> service --> api
    ingress --> mcp --> service
    api --> db
    init --> db
    api -->|"solo el 443"| hibp
    secrets -.-> pods
```

- **Dos pods de la API**, para que nadie note un deploy o la pérdida de uno. Un pod nuevo tiene que estar listo antes de que salga uno viejo, y el que sale sigue
  respondiendo 5 segundos: sin eso, algunas solicitudes se perdían en cada deploy.
- **Un pod de la base de datos.** Dos pedirían replicación, failover y respaldos, que son el trabajo de un servicio administrado o de un operator. Si ese pod se detiene, el
  sistema se detiene con él. Para una demostración está bien, y para algo serio existe la siguiente vista.
- **Dos verificaciones de salud.** `/health` dice que el proceso está vivo, y Kubernetes reinicia a quien la falla. `/health/ready` le pregunta a la base de datos, y quien
  la falla solo deja de recibir tráfico: reiniciar no traería de vuelta una base de datos.

### Una nube administrada: EKS con RDS, como referencia

> Esta vista **nunca se instaló en AWS**. El chart se probó en un clúster local, con bases de datos fuera de él, por TLS. La [guía de EKS y RDS](eks-rds.es-419.md) tiene los pasos y dice qué viene
> de la documentación de AWS.

```mermaid
flowchart TB
    people(["Personas y programas"])
    subgraph vpc ["VPC"]
        alb["Load balancer<br/>HTTPS, certificado, límite de solicitudes"]
        subgraph eks ["EKS"]
            subgraph pod ["Pods de la API, 2 o más"]
                init["init container: migrate"]
                api["API, Python o Go"]
                init -.->|"después"| api
            end
            secrets[/"Secrets: la URL con la contraseña,<br/>la CA de RDS, la clave de firma"/]
            policy{{"NetworkPolicy<br/>entra: 8000<br/>sale: DNS, base de datos, HTTPS"}}
        end
        sg{{"Security group de RDS<br/>entra: 5432 o 3306, desde el clúster"}}
        rds[("RDS, un primario<br/>PostgreSQL o MySQL")]
        nat["NAT gateway"]
    end
    hibp["Pwned Passwords"]

    people --> alb --> api
    secrets -.-> pod
    pod --> policy
    policy -->|"TLS, nombre verificado"| sg --> rds
    policy -->|"443"| nat --> hibp
```

**Lo que crece con más pods:** lo que la API hace sola. La mayor parte es bcrypt, así que más pods aguantan más logins a la vez.

**Lo que no crece:**

- **La base de datos.** Cada lectura y cada escritura van al único primario. Más pods solo le llevan más trabajo.
- **Las conexiones.** Cada pod abre hasta 10. Diez pods son 100, que es todo lo que PostgreSQL acepta por defecto, antes de que se conecte alguien más.
- **La búsqueda por parte de un nombre.** `%ana%` lee la tabla entera, porque un índice solo ayuda cuando se conoce el principio. Con muchos miles de usuarios hace falta otro tipo de índice.

**Su lugar en algo más grande:** un servicio que guarda cuentas para quienes las administran. Otros sistemas lo llamarían con un token personal cada uno. No es un login para otras
aplicaciones ("entrar con..."): para eso hay proveedores de OpenID Connect, listos y mejores en eso.

## El camino a la base de datos

Con una base de datos externa, el problema más común no está en el código: está en el camino. Una conexión solo funciona cuando **todas** las puertas
se abren, y casi todas fallan de la misma manera: en silencio.

```mermaid
flowchart TB
    pod["Pod de la API"] --> dns["1. El nombre se resuelve"]
    dns --> route["2. Hay una ruta, de ida y de vuelta"]
    route --> policy["3. La NetworkPolicy deja salir"]
    policy --> firewall["4. El firewall deja entrar"]
    firewall --> tls["5. El certificado es confiable"]
    tls --> login["6. El usuario puede entrar"]
    login --> db[("Base de datos")]
```

**Empieza aquí.** Este comando revisa las cuatro primeras de una vez, desde la red del propio pod. Funciona aunque el pod esté atascado en `Init`:

```bash
pod=$(kubectl -n dummy-user-manager get pod -o name \
  --selector app.kubernetes.io/component=api | head -n 1)
kubectl -n dummy-user-manager debug --quiet "$pod" --container=way-1 --profile=restricted \
  --image=ghcr.io/nielsencampos/dummy-user-manager:4.0.1 -- python -c "
import socket
host, port = 'db.example.com', 5432
for address in {found[4][0] for found in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}:
    try:
        socket.create_connection((address, port), 5)
        print(address, 'open')
    except OSError as error:
        print(address, type(error).__name__)"
sleep 10
kubectl -n dummy-user-manager logs "$pod" --container=way-1   # para repetirlo, usa otro nombre
```

| Dice | Significa | Ve a |
|---|---|---|
| `gaierror` | El nombre no se resuelve | Paso 1 |
| `TimeoutError` | Nadie respondió: algo en el camino descarta los paquetes | Pasos 2, 3 y 4 |
| `OSError`, junto a una dirección IPv6 | El pod no tiene IPv6 | Nada que hacer, si también hay una IPv4 |
| `ConnectionRefusedError` | Una máquina respondió, y nada escucha en ese puerto | La dirección y el puerto |
| `open` | La red está bien | Pasos 5 y 6 |

### La lista de verificación

Vistos desde la API, los pasos 2 a 4 son iguales: una conexión que se queda esperando. Así que revísalos en orden, cada uno con su comando.

1. **El nombre, y a dónde apunta.** El comando de arriba muestra la dirección. ¿Es la privada? Una nube puede dar una dirección pública a quien está fuera de su red, y una privada
   a quien está adentro. ¿Es IPv4 o IPv6, y la red del pod tiene esa?
2. **La ruta.** Las dos redes tienen que ser la misma, o estar unidas por un peering, un transit gateway, una VPN o un private endpoint, con una ruta **en los dos lados**: la respuesta también
   tiene que encontrar el camino de vuelta. En el nodo, `ip route get <dirección>` dice a dónde iría un paquete.

   Después busca **dos redes con las mismas direcciones**. Si Docker o el clúster usa un rango que también existe del otro lado de la VPN, los paquetes se quedan adentro y nunca salen. Docker toma
   `172.17.0.0/16` y los rangos siguientes, y las herramientas de Kubernetes suelen tomar los suyos de `10.0.0.0/8`. Para ver los que están en uso:

   ```bash
   ip route                                                      # lo que conoce esta máquina
   docker network inspect $(docker network ls -q) \
     -f '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'    # las redes de Docker
   kubectl get nodes -o jsonpath='{.items[*].spec.podCIDR}'      # los pods, en muchos clústeres
   ```

   Para elegir otros: `default-address-pools` en el `daemon.json` de Docker, `networks` en un archivo de Compose, y los rangos de los pods y de los servicios **cuando se crea el clúster**. Después es tarde.

   > Una historia real: alguien levantó un stack de Compose en un servidor, la red nueva tomó el mismo rango por el que la gente llegaba a ese servidor, y el servidor desapareció de la
   > red. Estaba encendido y sano, y nadie podía entrar a arreglarlo.
3. **La NetworkPolicy, que deja salir al pod.** `externalDatabase.cidrs` tiene que contener la dirección del paso 1, y `externalDatabase.port` es 5432 o 3306, salvo que digas otro.
   `kubectl -n dummy-user-manager get networkpolicy dummy-user-manager -o yaml` muestra lo que vale ahora.
4. **El firewall de la base de datos, o su security group, que deja entrar al pod.** ¿Desde qué dirección? La base de datos puede ver la del pod, la del nodo o la de un NAT. Lo dice el log del
   firewall, o un intento desde el propio nodo.
5. **TLS.** El certificado tiene que venir de la CA que está en el Secret y tener el mismo nombre que la URL. Desde una máquina que llega hasta ahí (para MySQL, `-starttls mysql` y 3306):

   ```bash
   openssl s_client -starttls postgres -connect db.example.com:5432 \
     -CAfile ca.pem -verify_hostname db.example.com -brief </dev/null
   ```

   Lo que quieres ver es `Verification: OK`. Si el puerto está abierto y esto se queda esperando, sospecha del tamaño de los paquetes en una VPN o un túnel (el MTU): el certificado es lo primero grande que pasa.
6. **El usuario.** La contraseña correcta no basta: MySQL ata a un usuario al lugar desde donde se conecta (`'dum'@'10.0.%'`), y PostgreSQL tiene una lista de quién puede venir de dónde, `pg_hba.conf`.

**¿A quién le toca cada uno?** El chart hace el paso 3 y entrega la CA del paso 5. Los demás son de quien administra la red y la base de datos. El log de `migrate` ayuda: `Database not ready yet`
cada 6 segundos es que nadie responde (pasos 2 a 4), y cada segundo es un servidor que rechaza (5 o 6).

Dos atajos que nunca valen la pena: una base de datos con dirección pública, y una puerta abierta a `0.0.0.0/0` o a su gemelo de IPv6, `::/0`. Hacen desaparecer el problema, y la base de datos con él.

## Cómo sabemos que las dos API son iguales

Piensa en dos cocinas y un menú. La API en Python y la API en Go son las cocinas. El menú es [`api/openapi.yaml`](../api/openapi.yaml): lo que se puede pedir. Pero un menú
no dice a qué sabe el plato, así que también hay una degustación: [más de 1.400 solicitudes](../api/cases), cada una con su respuesta exacta.

1. **Las respuestas se grabaron de la API en Python**, nunca se escribieron a mano. Si ella cambia, una prueba falla.
2. **La API en Go tiene que dar las mismas**, en las dos bases de datos: estado, encabezados y cuerpo, hasta el mensaje por una coma fuera de lugar en el JSON.
3. **Lo que una respuesta no muestra** está en el [contrato](contract.md) y en pruebas propias: qué se guarda, qué va al log, qué bloqueos se usan. Las contraseñas, los tokens y las invitaciones que hace una API se usan en la otra.
4. **La suite de QA recorre las dos como lo haría una persona**, también en un navegador, en las cuatro combinaciones, por TLS y en las imágenes finales.
5. **Y una vez con las dos al mismo tiempo en una sola base de datos**, como en un deploy que cambia una por la otra.

¿Valió la pena? Grabar las respuestas encontró dos bugs en la API en Python antes de que existiera una línea de Go. La historia está en [XOK](xok.es-419.md#lo-que-encontró-cada-exceso).

## Límites conocidos

No existe una solución sin fallas. Este proyecto busca evitar cada una, encontrar pronto las que se escapen y limitar el daño. Las que conocemos están escritas aquí.

| | Con qué |
|---|---|
| **Evitar** | Bloqueos en la base de datos, el contrato, versiones fijas |
| **Encontrar pronto** | Pruebas en las dos bases de datos, la verificación de readiness, una revisión de cada cambio antes del merge |
| **Limitar el daño** | Políticas de red, tokens cortos, un admin que siempre puede entrar, ningún secreto en el log |

Lo que conocemos, y se quedó como está:

- **Una sola base de datos, sin failover y sin respaldos nuestros.** En el clúster es un pod. Para cualquier cosa que importe, usa un servicio administrado.
- **Un logout no mata el access token**, que funciona hasta que expira, en 15 minutos como máximo. Bloquear o inactivar al usuario sí lo corta al instante.
- **Al último admin se lo puede atacar adivinando**, porque nunca se bloquea. Lo que frena el ataque es bcrypt y el límite de solicitudes en el ingress, que la API no tiene y tú debes configurar.
- **Muchas solicitudes a la vez pueden llenar la memoria** de un pod pequeño, aunque sean cortas y sin login. El límite para eso también está en el ingress.
- **La API en Python espera para siempre a un cliente que nunca termina su solicitud.** La de Go se rinde después de un minuto. El proxy de adelante tiene que hacerlo.
- **Una contraseña filtrada pasa cuando Pwned Passwords no responde.**
- **Las políticas de red filtran por dirección, no por nombre.** "HTTPS a internet" es más ancho que "HTTPS a Pwned Passwords". Se puede [ajustar](infrastructure.es-419.md#cómo-ajustar-la-salida-de-la-api).
- **El servidor MCP no puede saber quién hizo clic.** Si un host responde la pregunta por su cuenta, el servidor no se entera. Y quien tiene un token `read:write` puede llamar a la API sin ninguna pregunta.
- **Pasar a la otra base de datos detiene la API**, por segundos o minutos, según el tamaño.
- **Hay logs, y nada más para observar lo que pasa:** ni métricas, ni trazas, ni una tabla de quién cambió qué.
- **Nunca se probaron:** AWS ni otra nube, MariaDB, MySQL 8.4 y anteriores. PostgreSQL 18 pasó las pruebas una vez, y solo la 19 se prueba en cada cambio.

Si encuentras otro, [cuéntanos](../SECURITY.es-419.md) en privado cuando sea de seguridad, y en un issue cuando no lo sea.
