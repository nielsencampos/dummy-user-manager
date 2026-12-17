# 12. Un pod de base de datos, y políticas probadas

[English](0012-one-database-pod-and-tested-policies.md) · [Português (Brasil)](0012-one-database-pod-and-tested-policies.pt-BR.md) · **Español (Latinoamérica)**

**Aceptada**, en la 3.0.0 para PostgreSQL, para las dos bases de datos en la 4.0.0 · [Todas las decisiones](README.es-419.md)

## La situación

El chart de Helm tiene que servirle a quien quiere probar en cinco minutos y a quien ya tiene una base de datos administrada. Y crea políticas de red, que tienen una trampa: en un clúster cuya red no las aplica, se aceptan, no bloquean nada, y nadie se entera.

## Las opciones

Para la base de datos: un chart ya hecho por otra persona, un **operator** (un programa que cuida la base de datos por ti, con réplicas y respaldos), o un StatefulSet pequeño nuestro, con la imagen oficial.

Para las políticas: confiar en el YAML, o ponerlas a prueba.

## La decisión

Un StatefulSet nuestro, con un pod y un volumen, para probar. Para algo serio, `database.mode=external` recibe la dirección de una base de datos administrada, o de una que cuide un operator como CloudNativePG. El chart lo dice en vez de fingir.

Las políticas se ponen a prueba. Un script crea un clúster, instala cada una de las 8 combinaciones y, desde adentro de los pods, intenta lo que debería funcionar y lo que debería fallar. Después borra las políticas y verifica que lo bloqueado ahora pasa. Sin esa última parte, una red rota también parecería segura.

## Lo que cuesta y lo que da

- **Ningún chart ajeno cambia bajo nuestros pies**, y la base de datos funciona con las mismas restricciones que la API: sin root, y con un sistema de archivos de solo lectura.
- **Ninguna réplica, ningún failover, ningún respaldo** en el clúster. Si ese pod se detiene, la API se detiene.
- **La verificación toma unos 17 minutos** y necesita internet, así que no se ejecuta en cada cambio: solo a mano, antes de un release y después de tocar la red.
- **Se demostró en kind**, un clúster dentro de Docker. Otro plugin de red puede comportarse de otra manera, así que la [guía de EKS](../eks-rds.es-419.md#5-prueba-que-las-políticas-funcionan) tiene un comando para demostrarlo ahí.
