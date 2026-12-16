# 4. Las condiciones de carrera se resuelven en la base de datos

[English](0004-races-are-settled-in-the-database.md) · [Português (Brasil)](0004-races-are-settled-in-the-database.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, en la 3.0.0 para algunas, para todas en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Hay una condición de carrera cuando el resultado depende de cuál de dos solicitudes llega primero. Dos admins se eliminan entre sí en el mismo segundo, cada uno ve que el otro sigue ahí, y
el sistema se queda sin nadie. Con varias copias de la API, un bloqueo en la memoria de una sola no ayuda.

Hasta la 2.x esto no aparecía: la base de datos era DuckDB, un solo archivo que acepta un escritor a la vez, así que solo podía funcionar una copia de la API.

## Las opciones

- **El nivel de aislamiento más estricto** (`SERIALIZABLE`). La base de datos rechaza lo que no podría haber ocurrido una cosa a la vez. Las reglas se simplifican, cualquier transacción puede fallar, y las
  dos bases de datos lo hacen de maneras muy distintas.
- **Un número de versión en cada fila**, verificado al escribir. Bueno cuando el conflicto es sobre una fila. "Tiene que quedar un admin" es sobre varias.
- **Un servicio de bloqueos afuera**, como Redis. Una cosa más que mantener, y una más que se cae.
- **Bloqueos en las filas**, en la base de datos que ya está ahí.

## La decisión

Bloqueos de fila, con tres reglas: siempre en el mismo orden (primero los admins que pueden entrar, después el usuario), nunca con trabajo lento adentro, y siempre en una función que pueda ejecutarse otra vez si la
base de datos la termina por un deadlock. Para que haya un usuario por correo, un índice único.

Cada bloqueo tiene una prueba que falla sin él, en las dos bases de datos. Cuando las dos API funcionan al mismo tiempo, cada una espera los bloqueos de la otra, y eso también tiene una prueba.

## Lo que cuesta y lo que da

- **Vale para cualquier número de copias**, y para las dos API a la vez.
- **El código lee a un usuario dos veces**: antes del trabajo lento, y otra vez con la fila bloqueada.
- **El orden es una convención.** Nada en el lenguaje impide que alguien bloquee al revés. El deadlock que resulta se reintenta, no se evita.
- **Es difícil escribir bien una prueba de esto.** En MySQL, algunas pasaban sin nuestro bloqueo, porque la base de datos tenía los suyos. Hay que quitar el bloqueo y ver que la prueba falla.
