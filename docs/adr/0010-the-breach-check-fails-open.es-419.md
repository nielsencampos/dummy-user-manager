# 10. La verificación de filtraciones falla abierta

[English](0010-the-breach-check-fails-open.md) · [Português (Brasil)](0010-the-breach-check-fails-open.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, desde la 3.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Una contraseña que apareció en una filtración es la primera que prueba un atacante. [Pwned Passwords](https://haveibeenpwned.com/Passwords) conoce cientos de millones, y se le puede preguntar sin decirle la contraseña. Pero
es de otra persona, en internet. ¿Y si no responde?

## Las opciones

- **Rechazar la contraseña nueva** (fallar cerrada). Nadie define una contraseña débil, y una caída de ellos detiene a nuestros admins, quizás en medio de un incidente.
- **Aceptarla, con una advertencia** (fallar abierta).
- **Tener una copia de la lista aquí.** Ninguna dependencia, y muchos gigabytes que guardar y actualizar.

## La decisión

Aceptar, y escribir una advertencia en el log. La verificación protege de una mala elección, no de un ataque en curso. Tiene 3 segundos para cada etapa, y se puede configurar para rechazar (el valor por defecto), solo avisar o no enviar nada.

Una regla sobre quién puede entrar debe hacer lo contrario, y fallar cerrada. La diferencia es lo que se pierde en cada caso.

## Lo que cuesta y lo que da

- **Una caída de otros nunca es una caída de aquí.**
- **Un hueco silencioso, si nadie lee el log.** Pasó: en un clúster solo con IPv6, la regla de red del chart no dejaba salir esta llamada, y la verificación habría aceptado todo. Lo encontró la lectura de las reglas, y no una alarma. Está corregido.
- **Es la única llamada de la API a internet**, y las reglas de red tienen que permitirla.
