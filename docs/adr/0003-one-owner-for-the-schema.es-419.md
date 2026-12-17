# 3. Un solo dueño para el esquema

[English](0003-one-owner-for-the-schema.md) · [Português (Brasil)](0003-one-owner-for-the-schema.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, como paso separado desde la 3.0.0, para las dos API en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Dos API usan las mismas tablas, y varias copias de ellas arrancan al mismo tiempo. Alguien tiene que crear las tablas, y cambiarlas en la versión siguiente.

## Las opciones

- **La propia API lo hace al arrancar.** Simple, y era así hasta la 2.x. Con varias copias, todas lo intentan a la vez, y la API necesita, para siempre, permiso para cambiar tablas.
- **Cada API con sus migraciones.** Entonces hay dos descripciones de una misma cosa, y un día no coinciden.
- **Una sola herramienta, en un paso propio**, antes de cualquier API.

## La decisión

Alembic, en Python, es el único que toca las tablas, con cualquiera de las API. Se ejecuta como `migrate`: un init container en Kubernetes, un servicio que se ejecuta una vez en Compose. Un bloqueo en la
base de datos hace que las ejecuciones simultáneas se turnen.

Una migración solo agrega. Lo que ella vuelve inútil se quita en una versión posterior, porque durante un deploy los pods viejos todavía trabajan sobre las tablas nuevas.

## Lo que cuesta y lo que da

- **La API nunca cambia una tabla.** En el chart y en Compose todavía usa el mismo usuario de base de datos que `migrate`, que sí podría: separarlos quedó afuera.
- **Quien instala la API en Go también descarga la imagen de Python**, de unos 480 MB, para un paso de pocos segundos.
- **El código en Go tiene que saber qué versión de las tablas espera.** Una prueba compara ese número con las migraciones.
- **Volver atrás da trabajo.** La versión vieja no conoce las migraciones nuevas, así que las tablas tienen que volver primero.
- **Cada revisión se escribe dos veces**, porque MySQL no puede deshacer el cambio de una tabla y PostgreSQL sí.
