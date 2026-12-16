# 13. Nadie pasa por encima del branch main

[English](0013-nobody-bypasses-the-main-branch.md) · [Português (Brasil)](0013-nobody-bypasses-the-main-branch.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Un cambio entra en `main` solo por pull request, y solo con todas las verificaciones en verde. Hasta la 3.0.0, esa regla tenía una excepción: un admin del repositorio podía pasar por encima. El motivo era bueno. Con una sola persona a cargo, una regla
que sale mal podría dejar afuera a la única que sabe arreglarla.

Pero una excepción para el dueño es una excepción para quien tiene más prisa. Y este proyecto dice que nadie hace merge en rojo.

## Las opciones

- **Mantener la excepción**, y prometer que no se usa.
- **Pedir la aprobación de una segunda persona.** Mejor que cualquier verificación, e imposible cuando una sola persona mantiene el proyecto: nadie aprueba su propio pull request.
- **Ninguna excepción**, y la misma regla para todos.

## La decisión

Ninguna excepción. El historial ayudó: los últimos 40 cambios en `main` habían pasado la regla, y ninguno usó la excepción. No protegía a nadie, y solo decía que la regla no iba en serio.

Las aprobaciones exigidas siguen en cero, porque no hay nadie más a quien pedírselas. Lo que tiene que estar en verde es `ci-ok`, que espera a todas las demás verificaciones.

## Lo que cuesta y lo que da

- **Una corrección urgente también espera al CI**, unos 7 minutos. Si lo que se rompió es el propio CI, lo primero que hay que arreglar es el CI.
- **Todavía hay una salida, y hace ruido.** El dueño puede apagar la regla entera en la configuración de GitHub. Es un paso que alguien da a propósito, y que tiene que deshacer, y no un botón al lado del merge.
- **Protege de la prisa, y no del dueño.** Quien puede cambiar la configuración puede cambiar esta. Lo que protege de una cuenta robada es el login de GitHub.
- **La regla está en código**, en [`infra/github/main.tf`](../../infra/github/main.tf), así que devolver la excepción es un cambio que todos ven.
