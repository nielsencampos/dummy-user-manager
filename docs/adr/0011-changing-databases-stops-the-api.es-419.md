# 11. Cambiar de base de datos detiene la API

[English](0011-changing-databases-stops-the-api.md) · [Português (Brasil)](0011-changing-databases-stops-the-api.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, para la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Quien puede elegir una base de datos también puede querer cambiarla después, de PostgreSQL a MySQL o al revés, con los usuarios, las sesiones y los tokens.

## Las opciones

- **Escribir en las dos por un tiempo**, y después apagar la vieja. Nadie nota el cambio. También es el camino más difícil: cada escritura puede funcionar en una y fallar en la otra, y alguien tiene que encontrar y arreglar las diferencias.
- **Una herramienta de replicación**, que sigue los cambios de una y los repite en la otra. Correcta para una base grande, y un sistema más que aprender y ejecutar por una noche.
- **Detener, copiar, arrancar.**

## La decisión

Detener. `migrate-db` lee la base de datos vieja como estaba en un instante, escribe todo en una transacción, lo vuelve a leer y compara cada fila, y solo entonces confirma. Solo escribe en una base de datos vacía: las filas nunca se mezclan. La vieja solo se
lee, y se queda donde está.

Alrededor de eso, un script hace todo el cambio en Compose, y el chart lo hace en un clúster, rechazando cada paso dado demasiado pronto.

## Lo que cuesta y lo que da

- **Nunca hay dudas sobre cuál tiene razón**, y volver es fácil hasta que alguien escribe en la nueva.
- **La API queda fuera de línea:** cerca de un minuto en un clúster con pocos usuarios. La copia de 100.000 usuarios tomó menos de 40 segundos en una máquina.
- **El tiempo crece con los datos.** Para millones de usuarios, o para quien no puede detenerse, es la herramienta equivocada.
- **La copia tiene que conocer las tablas nuevas.** Una prueba falla cuando una migración agrega una columna que ella no copia.
