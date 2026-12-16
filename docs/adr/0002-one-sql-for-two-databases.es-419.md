# 2. Un SQL para dos bases de datos, y ningún ORM

[English](0002-one-sql-for-two-databases.md) · [Português (Brasil)](0002-one-sql-for-two-databases.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, sin ORM desde la 1.0, para dos bases de datos en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

La API tiene cuatro tablas y consultas simples, y tiene que comportarse igual en PostgreSQL y en MySQL. Un ORM (una biblioteca que convierte objetos en filas y escribe el
SQL por ti) es la respuesta habitual para las dos cosas.

## Las opciones

- **Un ORM**, como el de SQLAlchemy. Menos SQL que escribir, y conoce los dos dialectos. Pero lo difícil aquí son los bloqueos y lo que hace cada base de datos mientras espera, que un
  ORM no resuelve, y además esconde.
- **Un conjunto de consultas para cada base de datos.** Cada una en su mejor forma, y cada corrección hecha dos veces.
- **Un solo conjunto, escrito en lo que las dos entienden**, con el resto detrás de una interfaz.

## La decisión

La tercera. Los repositories tienen SQL puro, con parámetros. Lo que no se puede compartir está en las *engines*: la conexión, la cláusula que bloquea una fila, la búsqueda que ignora las mayúsculas y el
significado de cada código de error. Las dos API lo hacen de la misma manera.

Para caber en las dos, el SQL renuncia a algunas comodidades. No hay `RETURNING`, por ejemplo: la aplicación crea el ID y vuelve a leer la fila en la misma transacción.

## Lo que cuesta y lo que da

- **Se puede leer lo que se ejecuta.** La consulta lenta es la que está en el archivo, no una que armó una biblioteca.
- **Una regla nueva se escribe una vez**, y las pruebas la ejecutan en las dos bases de datos.
- **Nada impide escribir un SQL que solo una entiende**, salvo las pruebas.
- **Lo mejor de cada base de datos queda sin usar.** Es el precio de poder cambiar.
- **SQLAlchemy se instala de todos modos**, porque las migraciones lo necesitan, y le presta su pool de conexiones a MySQL. Ninguna consulta pasa por él.
- Con una sola base de datos, todo esto sería más simple. Es lo que recomendamos para la mayoría de los proyectos.
