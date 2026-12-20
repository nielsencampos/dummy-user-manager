# 6. Access tokens cortos, refresh tokens guardados

[English](0006-short-access-tokens-and-stored-refresh-tokens.md) · [Português (Brasil)](0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, desde la 2.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Después del login, cada solicitud tiene que demostrar quién la envió. Lo que sirve de prueba se puede copiar, así que la pregunta es por cuánto tiempo funciona una copia, y si alguien se da cuenta.

## Las opciones

- **Una sesión guardada en la base de datos, y una cookie.** Simple, y fácil de terminar. Es la mejor opción para la mayoría de los sitios. Aquí los clientes también son programas, y una cookie pide sus propios cuidados con las solicitudes falsificadas por otros sitios.
- **Un token de larga duración que se valida solo** (un JWT, que lleva una firma). Ninguna consulta para verificarlo, y ninguna manera de terminarlo antes de tiempo.
- **Dos tokens:** uno de corta duración que se valida solo, y uno de larga duración que se guarda y funciona una vez.

## La decisión

Dos. El access token es un JWT y dura 15 minutos. El refresh token es un texto aleatorio que dura 7 días, del que guardamos solo un hash. Usarlo da un par nuevo y gasta el anterior. Si aparece uno ya gastado, todas las
sesiones de ese usuario terminan: alguien tiene una copia, y no hay cómo saber quién.

La API igual lee al usuario en cada solicitud, así que el JWT ahorra la búsqueda de una sesión, no el viaje a la base de datos. Preferimos que un bloqueo valga al instante.

## Lo que cuesta y lo que da

- **Un refresh token robado se delata** la segunda vez que se usa.
- **Solo un canje deja un token gastado.** Un logout, una contraseña nueva, una inactivación y un refresh de un usuario bloqueado o inactivo borran los suyos, y el fin de todas las sesiones después de una copia también. Un dispositivo viejo que vuelve recibe un rechazo, y las sesiones abiertas desde entonces siguen.
- **Un logout termina el refresh token**, y el access token sigue hasta 15 minutos más. Una lista de tokens rechazados lo arreglaría, y sería la sesión guardada que evitamos.
- **Un logout con un token gastado también es una copia**, y termina todas las sesiones. Si no, quien canjeó la copia primero se quedaría con el token nuevo, y el cliente que hizo logout nunca volvería a mandar el viejo. Un cliente que hace logout con el token que acaba de canjear paga el mismo precio.
- **Un cliente que pierde la respuesta de un refresh tiene que hacer login otra vez.** Intentar con el mismo token parece un robo.
- **Una sola clave de firma para todas las copias de la API.** Quien la tenga puede hacerse pasar por cualquiera. Cambiarla termina los access tokens, pero las sesiones sobreviven, por los refresh tokens.
