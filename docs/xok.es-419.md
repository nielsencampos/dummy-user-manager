# XGH, CI/CD y XOK

[English](xok.md) · [Português (Brasil)](xok.pt-BR.md) · **Español (Latinoamérica)**

<p align="center">
  <img src="../assets/xok.svg" alt="Insignia XOK: un rayo cae sobre un pato de hule amarillo, que no se quita la corbata, dentro de un sello que dice eXtreme OverKill engineering" width="260">
</p>

Una API para administrar 26 usuarios inventados, con dos lenguajes, dos bases de datos, un chart de Kubernetes y más de 1.400 respuestas grabadas. ¿Por qué?

Porque este proyecto es una vitrina de dos extremos: el descuido y el exceso. Al ver los dos es más fácil encontrar el punto justo para tu trabajo, que casi nunca está aquí.

- [Los tres, en palabras simples](#los-tres-en-palabras-simples) · [El mismo cambio, de tres maneras](#el-mismo-cambio-de-tres-maneras)
- [Lo que basta para la mayoría de los proyectos](#lo-que-basta-para-la-mayoría-de-los-proyectos) · [Lo que encontró cada exceso](#lo-que-encontró-cada-exceso) · [Cuánto cuesta ser robusto](#cuánto-cuesta-ser-robusto)
- [Cómo se hizo este proyecto](#cómo-se-hizo-este-proyecto) · [Historias](#historias) · [El manifiesto](#el-manifiesto)

## Los tres, en palabras simples

### XGH

XGH significa *eXtreme Go Horse*. Es una broma brasileña: un método de trabajo de mentira, con su propia lista de reglas, que se ríe de programar con prisa y sin cuidado. Sus ideas, en nuestras palabras: la primera solución que se te ocurre es
la correcta. Un bug solo existe cuando alguien lo ve. Si compila, está listo. Cada arreglo trae problemas nuevos, y esos quedan para después.

La gente se ríe porque todos lo hemos hecho. Nadie lo planea. Es jueves, el cliente está esperando, y el comentario `TODO: arreglar esto` te deja la conciencia tranquila.

El [texto original](https://gohorse.com.br/extreme-go-horse-xgh.html) tiene 22 reglas. Está solo en portugués, y su lenguaje es grosero, con insultos que no repetimos ni compartimos.

### CI/CD

Este va en serio. Cuando varias personas cambian el mismo código, o una persona lo cambia en varios días, alguien tiene que verificar que las partes todavía funcionan juntas. CI/CD es dejarle eso a una máquina.

- **CI, integración continua:** cada cambio, por pequeño que sea, va a un lugar común, y una máquina arma todo y ejecuta las pruebas. Si algo se rompió, lo sabes en minutos, cuando todavía recuerdas qué hiciste.
- **CD tiene dos significados**, y mucha gente los confunde:
  - **Entrega continua** (*delivery*): después de las pruebas, la versión queda lista para instalarse. Una persona decide cuándo.
  - **Despliegue continuo** (*deployment*): no hay persona. Lo que pasa las pruebas va a producción solo.

Para quien escribe código, significa que "en mi máquina funciona" deja de ser un argumento, y que publicar una versión deja de ser un evento. GitHub tiene [una buena introducción](https://github.com/resources/articles/ci-cd), en inglés.

**Este proyecto hace entrega continua.** Desde un push hasta algo que se puede instalar:

1. Haces el push, y todo lo de abajo empieza solo, casi todo al mismo tiempo.
2. El código se revisa sin ejecutarlo: formato, tipos, errores comunes, ortografía, vulnerabilidades conocidas.
3. Las pruebas se ejecutan en un PostgreSQL real y en un MySQL real, para las dos API.
4. Un robot usa la API como la usaría una persona, también en un navegador, en cada combinación.
5. Las tres imágenes se construyen y se prueban. El chart de Helm se genera con cada opción. La documentación se revisa en tres idiomas, y se arma su sitio.
6. Una última verificación queda en verde solo si todas las demás lo están. Toma unos 7 minutos. Entonces una persona decide hacer el merge.
7. En `main`, las imágenes se publican con el número del commit. Cuando una persona crea un tag, como `v4.0.0`, se publican con esa versión, el chart después de ellas, y el sitio al final.

Y ahí se detiene. Nada se instala solo en ninguna parte: no hay un servidor nuestro esperándolo.

### XOK

XOK significa *eXtreme OverKill engineering*, la ingeniería del exceso extremo. No lo vas a encontrar en ningún libro, porque lo inventamos nosotros, aquí, como respuesta a XGH. Si uno hace de menos, el otro hace de más: todo lo que recomiendan las buenas prácticas, de una
sola vez, para un problema que no pidió nada de eso.

Es una broma que funciona. Todo en este repositorio se ejecuta, se prueba y se eligió por una razón. La broma es el tamaño del problema.

## El mismo cambio, de tres maneras

La tarea: **agregarle un teléfono al usuario.**

**XGH.** Son las 5:40 de la tarde de un viernes. Abres la base de datos de producción y agregas la columna a mano. Cambias el código en el servidor, que es más rápido. Funciona a la primera, con tu propio teléfono. El commit dice `ahora sí`, y el
siguiente, a las 6:15, dice `ahora sí que sí`. El lunes alguien pregunta por qué nadie sin teléfono puede entrar.

**Con CI/CD.** Creas un branch. La columna va en una migración, y es opcional. Escribes una prueba para un usuario con teléfono y otra para uno sin él. La máquina ejecuta todo, un colega lo lee, aprietas un botón. El
martes está en producción, y la única novedad es que no hay novedades.

**XOK.** Respiras hondo, y entonces:

1. Una migración, escrita dos veces, para dos bases de datos, con el camino de vuelta, y que pueda ejecutarse otra vez si queda a medias.
2. El comentario de la columna nueva en la base de datos, y su fila en el diccionario de datos, en tres idiomas, porque una prueba los compara.
3. La API en Python, y después la de Go, con el mismo mensaje para un número incorrecto, hasta la coma.
4. El contrato exportado otra vez, nuevas solicitudes grabadas para cada manera de equivocarse, y alguien que lee el diff.
5. La herramienta que copia una base de datos en la otra, que todavía no conoce la columna, y cuya prueba ya falló.
6. La herramienta del asistente de IA, con la pregunta que una persona tiene que responder antes de que cambie un teléfono.
7. Cuatro combinaciones, con y sin TLS, en las imágenes finales.

El teléfono sigue siendo opcional. El pato aprueba.

O, en música:

- **XGH es punk.** Tres acordes, el volumen al máximo, y commit.
- **CI/CD es el sencillo bien grabado.** Ensayado, a tempo, tres minutos, y suena bien en la radio.
- **XOK es rock progresivo.** Veinte minutos, un cambio de ritmo que nadie pidió y un solo de flauta porque se podía. A quien le gusta, cada segundo le parece necesario.

Este proyecto podía ser una canción de tres minutos sobre usuarios. Se volvió un álbum conceptual doble, con dos API, dos bases de datos y un pato con corbata en la portada. Los tres son buena música. El arte está en saber cuál pide el momento.

## Lo que basta para la mayoría de los proyectos

Esta es la parte para llevarte a casa. Tres cosas, y caben en una tarde:

1. **Fija las versiones**, para que nada cambie solo.
2. **Una prueba que recorra el camino principal**, en cada cambio. Entrar, hacer aquello por lo que la gente paga, ver el resultado.
3. **Nadie hace merge en rojo, ni siquiera el dueño.** La más difícil de las tres, porque la prisa siempre es del dueño.

Con ellas, actualizar un paquete vuelve a ser lo que debería: aburrido. Después, tema por tema:

| | XGH, y lo que cuesta después | Lo que hace este proyecto | **Lo que basta para la mayoría** |
|---|---|---|---|
| **Pruebas** | "Yo lo probé." Una vez, ayer, otra versión | Miles, en dos bases de datos, y pruebas que prueban las pruebas | El camino principal, y una por cada bug que arreglaste |
| **Secretos** | La contraseña en el código, "solo por ahora". Se queda en el historial para siempre | Hashes, claves generadas, y una búsqueda de cada secreto en los logs | Variables de entorno, `.env` fuera de git, y la alerta de secretos filtrados de tu plataforma |
| **Cambiar tablas** | A mano, en producción, de memoria | Migraciones para dos bases de datos, que solo agregan, con un bloqueo y un tiempo límite | Cualquier herramienta de migraciones, ejecutada antes de que arranque la versión nueva |
| **La base de datos** | La del tutorial | Dos, con el mismo comportamiento, y una herramienta para pasar de una a la otra | Una. Sin preferencia, PostgreSQL. Apréndela bien |
| **Reglas de red** | Todo abierto, hasta el día en que importa | Una política por pod, probada desde adentro en 8 combinaciones | La base de datos fuera de internet. Eso solo ya es casi todo |
| **Versiones** | `latest`, y una sorpresa un lunes | Digests, y pruebas que comparan los lugares donde están escritos | Un lockfile en el repositorio, y un robot que propone actualizaciones |
| **Documentación** | "El código es la documentación", dice quien lo escribió | Tres idiomas, con revisión de enlaces, gramática y estructura | Un README que lleve a alguien de cero a tenerlo funcionando, probado por otra persona |
| **Deploy un viernes** | A las 6 de la tarde, con el teléfono apagado | Nunca, y está en el [manifiesto](#el-manifiesto) | No, si volver atrás es difícil. Si es fácil y está probado, es un día como cualquiera |

A veces el punto justo está más cerca de XGH que de nosotros. Un script que vas a usar una vez no necesita pruebas. Un prototipo para saber si alguien quiere la cosa puede ser feo, siempre que **se tire a la basura después**, que es la parte que nunca ocurre.

## Lo que encontró cada exceso

El exceso cuesta tiempo. A veces devuelve un poco. Este es nuestro marcador, con lo que cada uno encontró aquí, y cuándo no lo necesitas:

| El exceso | Lo que cuesta | Lo que encontró | No lo necesitas cuando |
|---|---|---|---|
| **Grabar cada respuesta de la API** | Cambiar un mensaje es cambiar un archivo, y alguien lo lee | Dos bugs que ya estaban en la 3.0.0. Algunas personas no podían entrar con su correo tal como lo registraron, y una contraseña podía terminar en un salto de línea invisible | Solo tu sitio llama a tu API |
| **Quitar cada bloqueo para ver fallar la prueba** | Muchas ejecuciones, una por cada bloqueo y base de datos | Pruebas que pasaban por la razón equivocada: los bloqueos del propio MySQL escondían el que faltaba | Dos solicitudes nunca cambian lo mismo a la vez |
| **Pedirle a una persona que haga clic** | Media hora de alguien | Con cientos de pruebas pasando, una pregunta cortada por la mitad y una casilla que confundía a quien debía responder | Nunca. Esto hazlo siempre |
| **Una segunda revisión antes de cada merge, de quien no lo escribió** | Esperar | Una fecha que cambiaba cuando no debía, y un límite que faltaba: cinco solicitudes podían tumbar una copia de la API | Puedes saltarte la ceremonia, no el segundo par de ojos |
| **Releer las reglas de red** | Un mal chiste | Mira abajo | La base de datos está fuera de internet, y eso te basta |

Sobre ese último. Alguien hizo un chiste con `0.0.0.0/0`, la dirección que significa "todo el mundo", y su gemelo en IPv6. Para ver si el chiste era correcto, fuimos a leer nuestras propias reglas, y faltaba el gemelo. En un clúster solo con IPv6, la verificación de contraseñas
filtradas nunca habría podido salir, y habría aceptado cualquier contraseña, con solo una línea en el log para contarlo. Un juego de palabras encontró un hueco que ninguna prueba había encontrado.

La lección del marcador: **ningún tipo de prueba basta por sí solo.** Cada uno tiene un punto ciego. Y alguien tiene que probar las pruebas.

## Cuánto cuesta ser robusto

Aquí, cambiar el número de una versión se topa con un contrato y con un portero: [Jesús](#el-portero), la prueba que compara versiones. No se volvió más difícil cambiar las cosas. Una API entera en Go, una segunda base de datos y tres imágenes entraron sin que nadie cruzara los dedos en el merge. Se volvió más difícil **equivocarse**.

Pero tiene un precio. Cada cambio toma más tiempo. Hay más que mantener: por cada dos líneas de programa, unas tres de pruebas. Y el atajo que serviría en una tarde no pasa.

Para un banco o una compañía de teléfonos, es barato. Para una lista de compras, sería una locura. La robustez no es gratis, así que la pregunta nunca es "¿es una buena práctica?". Es **¿cuánto de esto necesita este proyecto?** Este lo tomó todo, a propósito, para mostrar cómo se ve.

También sabe dónde parar. No hay microservicios, ni frontend, ni ORM, ni envío de correos. La versión 5.0 ya tiene nombre en clave, *XOKzão* ("gran XOK", en portugués): los 26 usuarios repartidos en 5 servicios que se hablan por una cola. No va a ocurrir.
Saber qué rechazar es la mitad de la lección.

## Cómo se hizo este proyecto

Hay maneras de organizar el trabajo, y tienen nombre. En resumen, y cada una con un lugar para leer más:

**Waterfall, o cascada.** El trabajo baja por escalones, y cada uno termina antes del siguiente: entender, diseñar, construir, probar, entregar. El plan se aprueba al principio, y cambiarlo después sale caro, así que hay mucho cuidado antes de la primera línea. Sirve donde volver atrás es imposible o carísimo,
como en un puente. Duele cuando recién al final descubres que construiste lo que no era. [Más](https://es.wikipedia.org/wiki/Desarrollo_en_cascada).

**Ágil.** No es un método, es un conjunto de valores, escrito en 2001: personas por encima de procesos, software que funciona por encima de documentos, trabajar con el cliente por encima de discutir el contrato, y responder al cambio por encima de seguir el plan. En la práctica: entregar una parte pequeña, mostrarla, aprender, elegir la siguiente.
Sirve cuando nadie sabe todavía la respuesta completa. Duele cuando se vuelve una excusa para no tener plan. [El manifiesto](https://agilemanifesto.org/iso/es/manifesto.html).

**Scrum.** Una manera de ser ágil, con ritmo. El trabajo avanza en *sprints*, ciclos de un mes o menos, cada uno con un objetivo. Hay tres roles: quien decide qué vale más (el Product Owner), quienes construyen (los Developers) y quien cuida el proceso (el Scrum Master). Una lista de todo lo que se quiere, un pedazo de ella para este
sprint, una reunión corta por día y, al final, una para mostrar el resultado y otra para mejorar. Una idea nueva espera al próximo sprint. Sirve para un equipo con un producto. Duele cuando solo quedan las reuniones. [La guía](https://scrumguides.org/docs/scrumguide/v2020/2020-Scrum-Guide-Spanish-Latin-South-American.pdf).

**Kanban.** El trabajo está en un tablero, en columnas como "por hacer", "haciendo" y "hecho", y la regla principal es un **límite a cuánto se hace al mismo tiempo**. Nada nuevo empieza antes de que algo termine. No hay sprints, y el plan puede cambiar cualquier día, siempre que se termine lo que se empezó. Sirve para trabajo que llega todo
el tiempo, como el soporte. Duele sin el límite, cuando es solo una pared llena de tarjetas. [La guía](https://kanbanguides.org/the-kanban-guide/2020.12/pdf/kanban-guide.v2020.12.es.pdf).

### ¿Y aquí?

La versión 4.0 no fue ninguno de ellos, y fue un poco de cada uno.

**Por fuera, cascada.** Había un plan escrito antes del código, con fases en un orden que no se podía cambiar: primero congelar lo que la API responde, después la segunda base de datos, después el segundo lenguaje, después las imágenes, y este texto cerca del final. Cada fase congelaba algo que la siguiente copiaba. Copiar algo que todavía
se mueve es copiarlo dos veces.

**Por dentro, ágil.** Cada fase fue una entrega pequeña: construida, probada, revisada y con su propio merge. Y el plan cambió en el camino, bastante. La fase que grabó las respuestas encontró dos bugs, así que nació una fase "0b" para arreglarlos antes de que Go los copiara. Los comentarios en la base de datos fueron una idea de la mitad del camino.
El servidor MCP como servicio también. Lo que se decidió, y por qué, se escribió en el plan en el momento.

**En el medio, un tablero.** Una tabla con una línea por fase, de qué dependía, y una casilla para marcar. Una fase empezaba solo cuando estaban listas las que necesitaba, y algunas avanzaron a la vez, cuando casi no se tocaban entre sí.

**Nada de Scrum.** Sin sprints, sin roles, sin reunión diaria. Con una persona que decide, y un asistente de IA que escribió buena parte del código en sesiones separadas, una reunión diaria sería una persona hablando con un pato. Lo que, para ser justos, también ocurrió.

**Lo que costó.** Todo sale en una sola versión, al final. Así que los arreglos de la primera fase esperaron a la última para llegar a quien usa el proyecto. La actualización es más grande, y hubo que probarla entera. Y por un tiempo lo que estaba en `main` no era lo que se podía instalar. Con gente esperando, versiones más pequeñas habrían sido la
elección correcta.

## Historias

### Por qué "dummy", y por qué un pato

Los usuarios son inventados: *dummy data*, datos de mentira. El nombre también les hace un guiño a aquellos viejos libros amarillos que explicaban cosas difíciles en palabras simples, sin ninguna vergüenza de no saber todavía. Este proyecto intenta hacer lo mismo con Kubernetes, los bloqueos y los contratos.

Y el pato es de hule, ese al que los programadores le explican su código, línea por línea, hasta que encuentran el bug por su cuenta. Este usa corbata porque también asiste a las reuniones de arquitectura. Tuvo cuatro versiones de su insignia antes de que existiera una sola línea de Go.

### El portero

Dependabot es un robot que propone actualizaciones. Una semana llegó con dos, con el mismo botón verde. En la puerta estaba Jesús, que es como llamamos a las pruebas que comparan versiones:

> — Buenas tardes, vengo a actualizar uv.<br>
> — ¿Solo en la imagen? ¿Y en el CI?<br>
> — Bueno... vuelvo otro día.<br>
> — ¿Y ese MySQL 26.7 que viene contigo?<br>
> — Es solo una actualización de un paquete...<br>
> — Ese ni entra. Aquí solo LTS, con credencial.

Las cosas ya no son como antes, Dependabot.

La primera cambiaba una versión en uno de los dos lugares donde está escrita, y una prueba exige que los dos sean iguales. La segunda parecía igual, y no lo era: MySQL ahora cuenta sus versiones por año y mes, y la 26.7 no es una de las que tienen soporte largo (LTS). Habría llevado la base de datos a otra línea, con el nombre de "actualización de
un paquete". Famosas últimas palabras, junto a "va a ser rápido" y "no hace falta probar, cambié una sola línea".

Lo que enseña, sin chiste: un robot que actualiza es buena compañía para una prueba que dice que no. Uno sin la otra es la mitad del trabajo.

### La prueba que no se ejecutó

Go es astuto: si nada cambió desde la última vez, muestra el resultado anterior en vez de ejecutar la prueba otra vez. Pero nuestras respuestas grabadas están fuera de la carpeta de Go, así que no ve cuándo cambian. Rompimos una respuesta a propósito, y las pruebas dijeron: pasó.

En la pantalla, al lado, había una palabrita: `(cached)`. Ya estaba ahí en dos revisiones anteriores, y nadie la había leído. En la máquina del CI las pruebas se ejecutaron de verdad todas las veces, como muestran los logs, así que nada incorrecto pasó. El arreglo fue una opción, `-count=1`.

Una prueba que miente es peor que ninguna. "Pasó" no basta: mira si se ejecutó. Y el ritual más antiguo del oficio, cerrar todo, limpiar la caché y ejecutarlo de nuevo, solo por si acaso, esta vez era la respuesta correcta.

### Fe, con camino de vuelta

Un script pasa la instalación entera de una base de datos a la otra. Para confiar en él, lo hicimos fallar a propósito: en cada paso, antes, después, y con alguien apretando Ctrl-C en el medio. 38 veces. Después, 20 más, cada una interrumpida en un momento distinto. En todas, el sistema volvió solo con la base de datos anterior. Alrededor de la número veinte de esa última ronda quedó claro que el trabajo pedía un poco de XGH en la
sangre, o fe. De ahí salió una de las reglas de abajo.

## El manifiesto

Con la debida solemnidad, las reglas de eXtreme OverKill engineering:

1. **"Vuestra Merced solicitará, en una era futura, aquello que la etapa actual ya está resolviendo."**<br>
   *Proverbio en español arcaico.* En el de hoy: un día lo ibas a pedir, así que ya está hecho.
2. **Todo exceso es innecesario, hasta que encuentra el primer bug.**
3. **Puede crecer todo lo que quiera, siempre que las pruebas crezcan también.**<br>
   ¿Es grande? Lo es. Pero cada pedazo tiene una prueba, una razón y alguien que intentó derribarlo.
4. **Ten miles de pruebas automáticas, y aun así pídele a alguien que haga clic.**
5. **Quítale el candado a la puerta y mira si suena la alarma.** Una prueba que nunca falló todavía no demostró nada.
6. **`latest` no es una versión. Es un estado de ánimo.**
7. **XGH es tener fe. XOK es tener fe y un script que vuelve atrás solo.**
8. **Todo "¿estás seguro?" lo escribió alguien a quien nadie se lo preguntó.**<br>
   Nuestro script que cambia de base de datos pregunta una vez, y nunca borra la anterior: solo dice dónde está.
9. **En caso de emergencia, rompe el vidrio. Detrás hay una nota: arregla el CI.**

Y la regla de oro:

> **Nada de deploys el viernes por la noche, ni con 1.400 pruebas en verde. El pato también tiene fin de semana.** 🦆

*Llévate los patrones, deja el exceso.* Si quieres ver cómo funciona todo, ve a la [arquitectura](architecture.es-419.md). Si quieres saber por qué, ve a las [decisiones](adr/README.es-419.md). Y si acabas de llegar, el [mapa](tree.es-419.md) muestra dónde está cada cosa.
