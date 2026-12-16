# 5. El último admin nunca se bloquea

[English](0005-the-last-admin-is-never-blocked.md) · [Português (Brasil)](0005-the-last-admin-is-never-blocked.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, para la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

Cinco contraseñas incorrectas seguidas bloquean una cuenta, hasta que un admin la desbloquea. ¿Y si es la del único admin? Cualquiera que supiera su correo podría cerrar el sistema en pocos segundos, sin ninguna contraseña.

## Las opciones

| | Nunca bloquear al último admin | Bloquear por unos minutos |
|---|---|---|
| La regla | Un login incorrecto cuenta, y nunca bloquea al último admin que puede entrar | Todo bloqueo termina solo |
| ¿Cierra el hueco? | Sí: un admin siempre puede entrar | En parte: cinco contraseñas incorrectas cada pocos minutos lo dejan afuera |
| El costo | Ninguna columna ni configuración nueva | Una fecha, una configuración, y "bloqueado" cambia de sentido en las dos API |
| El lado débil | Esa cuenta se puede atacar adivinando, sin límite | Todas se pueden, despacio |

## La decisión

Nunca bloquear al último. "Último" cuenta solo a quien de verdad puede entrar: activo, no bloqueado y con contraseña. La misma regla se niega a borrar, inactivar o quitarle el rol a ese admin.

## Lo que cuesta y lo que da

- **Siempre hay una entrada.** Sin restaurar un respaldo, sin tocar la base de datos a mano.
- **Adivinar en esa cuenta no tiene límite en la API.** bcrypt hace lento cada intento, las reglas de contraseña hacen largo el camino, y una advertencia va al log. El límite de verdad le toca al ingress, y quien instala tiene que configurarlo.
- **Contar pide bloquear las filas de todos los admins**, para que dos bajo ataque no queden bloqueados en el mismo instante.
- Con dos admins o más, todos menos uno todavía pueden quedar bloqueados. El que queda desbloquea a los demás.
