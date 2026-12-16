# 9. Go con la biblioteca estándar

[English](0009-go-with-the-standard-library.md) · [Português (Brasil)](0009-go-with-the-standard-library.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, para la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

La segunda API tenía que ser natural para quien escribe Go, e igual a la primera hasta en los mensajes. Los dos deseos tiran para lados distintos.

## Las opciones

- **Un framework** (Gin, Echo, Fiber) con una biblioteca de validación. Rápido para empezar. Pero sus mensajes y el orden de los errores son suyos, y el contrato pide los de Pydantic.
- **La biblioteca estándar**, con un paquete solo para lo que no tiene.

## La decisión

`net/http` para las rutas, `database/sql` para las dos bases de datos, `log/slog` para el log. De afuera vienen los dos drivers de base de datos, el JWT y los paquetes del propio equipo de Go para bcrypt y para los nombres de dominio internacionales.

Escribimos lo que el contrato exige y ninguna biblioteca da: un lector de JSON que cuenta la posición de un error como Python, la validación con los mismos textos y las reglas de los correos. Cada uno se comparó con la versión en Python en entradas al azar.

## Lo que cuesta y lo que da

- **Una imagen de 18 MB**, con el programa, los certificados y nada más. En reposo usa unos pocos megabytes de memoria, donde la de Python usa cerca de cien.
- **Pocas dependencias** que actualizar y en las que confiar.
- **Un lector de JSON propio es algo que nadie debería querer.** Solo existe porque el contrato incluye la posición de una coma. Sin esa exigencia, `encoding/json` es la respuesta correcta.
- **Lo que un framework da gratis queda a nuestro cargo**: la redirección de la barra final, el 405, los límites de tamaño y de tiempo.
- **La tabla de rutas es segura por defecto.** Una línea que no dice nada pide un login y rechaza los tokens personales, lo que fue fácil en una tabla nuestra.
