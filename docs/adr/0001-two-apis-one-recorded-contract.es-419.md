# 1. Dos API, un contrato grabado

[English](0001-two-apis-one-recorded-contract.md) · [Português (Brasil)](0001-two-apis-one-recorded-contract.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, para la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Quien instala el proyecto elige una API en Python o una en Go. Eso solo vale algo si nadie puede distinguirlas desde afuera.
Un archivo OpenAPI dice qué campos recibe una ruta. No dice que un nombre con un número recibe este mensaje y no aquel, ni qué error
va primero cuando hay dos.

## Las opciones

- **Solo el archivo OpenAPI.** Barato, y cada equipo llena los huecos a su manera. Las diferencias aparecen en producción.
- **Generar las dos a partir de una descripción.** Los generadores de código cubren tipos y rutas, y se detienen donde empiezan las reglas.
- **Escribir a mano las respuestas esperadas.** Prueba lo que el autor recordó, que no es lo mismo que lo que la API hace.
- **Grabar lo que responde la API que ya existe**, y exigirle lo mismo a la otra.

## La decisión

Grabamos. En [`api/cases/`](../../api/cases) hay más de 1.400 solicitudes en JSON puro, cada una con el estado, los encabezados y el cuerpo que dio la API en Python. Las pruebas del propio
Python comparan con ellas, y las de Go también, en las dos bases de datos. Lo que una respuesta no muestra, como los bloqueos y los logs, está escrito en el [contrato](../contract.md) (en inglés).

Cuando la página y el código no coinciden, la razón la tiene el código.

## Lo que cuesta y lo que da

- **Todo cambio en una respuesta es un cambio visible**, en un archivo que alguien lee. Una versión nueva de una biblioteca que cambia el texto de un error también hace fallar las pruebas.
- **Encontró bugs antes de que Go existiera.** Para grabar una respuesta hay que mirarla, y dos estaban mal.
- **Quien graba acepta lo que diga la aplicación**, con bugs y todo. La verificación de verdad es una persona que lee el diff.
- **Go heredó detalles que nadie elegiría**, como un encabezado `Allow` incompleto. Ser igual le ganó a ser bonito.
- **Dos implementaciones son el doble de trabajo, para siempre.** Tiene sentido en una vitrina. Fuera de ella, elige una.
