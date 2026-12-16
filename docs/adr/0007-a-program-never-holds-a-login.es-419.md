# 7. Un programa nunca tiene un login en sus manos

[English](0007-a-program-never-holds-a-login.md) · [Português (Brasil)](0007-a-program-never-holds-a-login.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, para la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Un programa que usa la API, como el servidor MCP, necesita una credencial que funcione sin nadie presente. Hasta la 3.x tenía el correo y la contraseña de un admin en un archivo de configuración. Quien leyera ese archivo se convertía
en el admin, y podía cambiarle la contraseña.

Hay una segunda mitad. Un programa puede crear un usuario, y ese usuario necesita una primera contraseña. Si el programa la ve, puede entrar como él. Con un modelo de IA, además quedaría en una conversación.

## Las opciones

Para la credencial: seguir con la contraseña, tener un tipo de cuenta aparte para programas, o dejar que cada persona cree **tokens personales**, como en GitHub.

Para la primera contraseña: el programa inventa una, la API envía un **correo** con un enlace, la API le devuelve una **invitación** al programa, o un admin busca la invitación **fuera** del programa.

## La decisión

Tokens personales, que una persona crea después de hacer login. Cada uno tiene nombre, vencimiento y alcance: solo leer, o leer y escribir. Puede lo que puede su dueño, menos todo lo que toca una credencial: no
crea tokens, no define una contraseña y no lee una invitación.

Un usuario creado sin contraseña queda *pendiente*. La respuesta dice solo eso. Un admin que hizo login pide la invitación, que se muestra una vez, funciona una vez y dura 24 horas.

## Lo que cuesta y lo que da

- **Un token filtrado se termina cuando lo revocas.** No puede dejar otra puerta abierta detrás.
- **Cada solicitud busca el token en la base de datos**, para que una revocación valga al instante. Su último uso se guarda como máximo cada 5 minutos, para que leer no se convierta en escribir.
- **Una ruta nueva está cerrada para estos tokens** hasta que alguien la abra por escrito.
- **Hay un paso a mano:** el admin tiene que hacer login, obtener la invitación y entregarla, de una manera segura que queda a su cargo.
- **Sin correo tampoco hay "olvidé mi contraseña".** Un admin tiene que definir otra. El correo traería un servidor, un secreto más y una salida más de la red.
- **Un token que escribe sigue siendo poderoso.** Puede inactivar personas. Dale una vida corta.
