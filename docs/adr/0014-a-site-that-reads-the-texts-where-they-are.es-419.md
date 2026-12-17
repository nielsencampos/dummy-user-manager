# 14. Un sitio que lee los textos donde están

[English](0014-a-site-that-reads-the-texts-where-they-are.md) · [Português (Brasil)](0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

La documentación se lee bien en GitHub, pero ahí no hay búsqueda, ni menú, ni forma de cambiar el idioma de una página sin buscar el enlace. Un sitio da todo eso. Y trae un riesgo que todo proyecto conoce: dos copias del mismo
texto, y una de ellas vieja.

## Las opciones

- **No tener sitio.** Nada que mantener. GitHub ya muestra los archivos.
- **Docusaurus.** Completo, y quiere cada idioma en su carpeta: copias, o mover todos los textos.
- **Hugo.** Un solo programa, sin paquetes, y entiende nombres como `xok.pt-BR.md`. El aspecto quedaría a nuestro cargo.
- **Starlight.** Hecho para documentación, con la búsqueda, el menú, los idiomas y el tema oscuro listos. Quiere un título escrito de una forma especial en cada archivo, una carpeta por idioma, y trae unos 300 paquetes de npm.

## La decisión

Starlight, con su propio aspecto y nuestros colores. El sitio se adapta a los textos, y nunca al revés: no tienen nada que solo el sitio conozca. Un script pequeño, [`site/prepare.mjs`](../../site/prepare.mjs), arma las páginas
durante el build, a partir de los archivos del repositorio. Git ignora lo que escribe, así que no hay una segunda copia que envejezca.

El CI construye el sitio en cada cambio, sigue cada enlace como lo haría un visitante y dibuja cada diagrama en un navegador real. Solo se publica con un release: lo que está en línea nunca describe algo que nadie puede instalar todavía.

## Lo que cuesta y lo que da

- **Un solo texto, en dos lugares para leerlo.** Una página nueva en `docs/` aparece sola en el sitio.
- **Node y unos 300 paquetes**, en un proyecto que no tenía ni uno ni otros. Tienen la versión fija, solo sirven para armar el sitio, y ninguno llega a una imagen. Aun así, cada uno es código de otra persona que se ejecuta en nuestro CI.
- **El script es nuestro.** Cuando Starlight cambie la forma de leer una página, lo arreglamos nosotros.
- **Un error de tipeo corregido hoy sale en línea con la próxima versión**, y en GitHub al instante.
