# EKS y RDS

[English](eks-rds.md) · [Português (Brasil)](eks-rds.pt-BR.md) · **Español (Latinoamérica)**

Cómo ejecutar el chart de Helm en Amazon EKS con su base de datos en Amazon RDS, con cualquiera de las dos API y cualquiera de las dos bases de datos. Es el ejemplo de
[base de datos externa](../README.es-419.md#base-de-datos-externa-databasemodeexternal) en una nube administrada.

> **Qué se probó:** el chart se probó en [kind](https://kind.sigs.k8s.io/), con bases de datos fuera del clúster por TLS, y **no en
> EKS ni con RDS**. Lo que esta página dice sobre AWS viene de su documentación, leída el 2026-12-16 y enlazada en cada punto. Pruébalo en una cuenta tuya
> antes de contar con esto.

Muestra lo que necesita este proyecto, y no cómo crear una VPC, un clúster o una instancia.

## Las versiones

| Base de datos | En RDS | Probada aquí |
|---|---|---|
| MySQL | [9.7.4](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/MySQL.Concepts.VersionMgmt.html) | 9.7.4, la misma |
| PostgreSQL | [Hasta la 18](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html) | 19. Las pruebas también pasaron una vez en la 18.7, pero nada las repite ahí |

MySQL 8.4 y las versiones anteriores nunca se probaron.

## 1. Activa las políticas de red

El chart crea una NetworkPolicy para cada pod, y el plugin de red de EKS, el Amazon VPC CNI, solo las aplica cuando
[una opción de su add-on está activa](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html). Si está inactiva, no bloquean
nada, y nada lo avisa.

```bash
# Esto reemplaza toda la configuración del add-on: si el tuyo ya tiene una, agrégale esta clave
aws eks update-addon --cluster-name <cluster> --addon-name vpc-cni \
  --resolve-conflicts PRESERVE --configuration-values '{"enableNetworkPolicy": "true"}'
```

- Solo valen en [nodos Linux de EC2](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy.html), no en Fargate ni en Windows.
- Un pod nuevo [acepta y envía cualquier cosa](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) por un momento, hasta que sus
  políticas llegan al nodo.
- Un clúster IPv4 ignora las reglas de IPv6, y al revés. No hay nada que cambiar en el chart.

El [paso 5](#5-prueba-que-las-políticas-funcionan) demuestra que funcionan.

## 2. El camino a la base de datos

Se tienen que abrir dos puertas, y las dos empiezan cerradas. Si una sigue cerrada, nada rechaza la conexión: solo
espera hasta que se agota el tiempo.

1. **El security group de la instancia** deja entrar al clúster, en el 5432 o el 3306. Como origen, usa
   [otro security group](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Overview.RDSSecurityGroups.html), el de los nodos: un managed node group
   tiene el [del clúster](https://docs.aws.amazon.com/eks/latest/userguide/sec-group-reqs.html). Desde otra VPC, como una con peering, la instancia ve
   [la dirección del nodo](https://docs.aws.amazon.com/eks/latest/userguide/external-snat.html) y no la del pod.
2. **La NetworkPolicy de la API** la deja salir, hacia `externalDatabase.cidrs`. Usa los rangos de las subredes del subnet group de la instancia, todos, y nunca la dirección de la
   instancia, que [cambia en un failover](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html).

Mantén la instancia privada, sin acceso público. Nunca abras ninguna de las dos puertas a `0.0.0.0/0`.

Después, dale a la API un usuario propio, y no el master. Conéctate desde algún lugar dentro de la VPC y elige una contraseña solo con letras y dígitos:

```sql
-- PostgreSQL. \password la pregunta y no la muestra
CREATE ROLE dum LOGIN;
\password dum
GRANT dum TO CURRENT_USER;
CREATE DATABASE dummy_user_manager OWNER dum;

-- MySQL
CREATE DATABASE dummy_user_manager;
CREATE USER 'dum'@'%' IDENTIFIED BY '<contraseña>';
GRANT ALL ON dummy_user_manager.* TO 'dum'@'%';
```

## 3. Los Secrets

El namespace y el Secret `dum-api` son los de [Ejecutar en Kubernetes](../README.es-419.md#ejecutar-en-kubernetes). La base de datos necesita dos más: la URL, con el nombre del
endpoint, y los [certificados de RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html).

```bash
# url.env tiene una línea (o mysql:// y 3306):
#   database-url=postgresql://dum:<contraseña>@<instancia>.<id>.<región>.rds.amazonaws.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env

curl -fsSLo rds-ca.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=rds-ca.pem
```

Usa el endpoint como lo da RDS: el certificado tiene ese nombre, y uno tuyo delante no coincidiría.

Para guardar las contraseñas en AWS Secrets Manager, algo tiene que traerlas a estos Secrets de Kubernetes, como el operador External
Secrets. El chart solo lee los Secrets, así que no importa quién los escribe. Ese camino no se probó.

## 4. Instala

```bash
helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.0 --namespace dummy-user-manager --wait \
  --set auth.existingSecret=dum-api \
  --set api.implementation=go \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.0.1.0/24,10.0.2.0/24}'
```

Los nodos descargan las imágenes de GHCR, y la verificación de contraseñas filtradas va a `api.pwnedpasswords.com`: las subredes privadas necesitan un NAT gateway para las dos cosas.
Sin él, la verificación acepta cualquier contraseña, con una advertencia en el log.

## 5. Prueba que las políticas funcionan

Desde un pod de la API, con su propia red, esto intenta llegar al puerto 80 de una dirección pública. La política solo permite el 443:

```bash
pod=$(kubectl -n dummy-user-manager get pod -o name \
  --selector app.kubernetes.io/component=api | head -n 1)
kubectl -n dummy-user-manager debug --quiet "$pod" --container=check-1 --profile=restricted \
  --image=ghcr.io/nielsencampos/dummy-user-manager:4.0.0 -- python -c "
import socket
try:
    socket.create_connection(('1.1.1.1', 80), 5)
    print('NOT enforced: the policies block nothing')
except OSError as error:
    print('Enforced:', error)"
sleep 10
kubectl -n dummy-user-manager logs "$pod" --container=check-1   # ejecútalo de nuevo con otro nombre
```

Sin ninguna salida a internet, también dice `Enforced`. La verificación de contraseñas filtradas distingue los dos casos, porque necesita el 443: crear un usuario con
`Password1!` tiene que dar un 422.

## 6. Ábrelo al mundo

El chart solo expone la API dentro del clúster. El HTTPS, el dominio y el límite de solicitudes son del ingress. En AWS suele ser un Application
Load Balancer (ALB), que el [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/aws-load-balancer-controller.html) crea a partir de
[un Ingress](https://docs.aws.amazon.com/eks/latest/userguide/alb-ingress.html) como este:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: dummy-user-manager
  namespace: dummy-user-manager
  annotations:
    alb.ingress.kubernetes.io/scheme: internet-facing
    alb.ingress.kubernetes.io/target-type: ip
    alb.ingress.kubernetes.io/healthcheck-path: /health/ready
    alb.ingress.kubernetes.io/listen-ports: '[{"HTTPS": 443}]'
    alb.ingress.kubernetes.io/certificate-arn: <el certificado, de ACM>
    alb.ingress.kubernetes.io/wafv2-acl-arn: <la web ACL con el límite de solicitudes>
spec:
  ingressClassName: alb
  rules:
    - host: users.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: dummy-user-manager
                port:
                  name: http
```

- **El límite de solicitudes** es una [regla basada en tasa](https://docs.aws.amazon.com/waf/latest/developerguide/waf-rule-statement-type-rate-based.html) de AWS WAF.
  Importa sobre todo en `/auth/token`: consulta [Seguridad](../README.es-419.md#seguridad).
- **El servidor MCP** necesita un Ingress propio, hacia el Service `dummy-user-manager-mcp`, con su nombre en `mcp.allowedHosts` y `/health` como
  health check. Rechaza un `Host` que no conoce, así que activa
  [la conservación de ese encabezado](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html), que viene desactivada, y
  dale a cada solicitud más que sus 60 segundos:

  ```yaml
  alb.ingress.kubernetes.io/load-balancer-attributes: routing.http.preserve_host_header.enabled=true,idle_timeout.timeout_seconds=75
  ```

## Quién necesita un rol

La API, las migraciones y el servidor MCP no llaman a nada en AWS, así que no necesitan un rol. Lo que trabaja alrededor de ellos sí, y sin su rol
el error aparece lejos de la causa:

| Parte | Hace falta cuando | Sin su rol |
|---|---|---|
| [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/lbc-helm.html) | Usas un ALB | El Ingress nunca recibe una dirección. El motivo está en el log del controller |
| [Driver CSI de EBS](https://docs.aws.amazon.com/eks/latest/userguide/ebs-csi.html) | Solo con `database.mode=local`. Con RDS no se aplica | El volumen se queda en `Pending`, y el pod de la base de datos también |
| External Secrets | Las contraseñas están en Secrets Manager | El Secret nunca se crea, y los pods se quedan en `CreateContainerConfigError` |

- [EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/automode.html) ya trae el balanceo, el almacenamiento y las políticas de red. Para `database.mode=local`,
  todavía [necesita una StorageClass](https://docs.aws.amazon.com/eks/latest/userguide/create-storage-class.html) creada por ti.
  Su DNS es [un servicio de cada nodo](https://docs.aws.amazon.com/eks/latest/userguide/auto-networking.html), sin pods, y las políticas del chart solo permiten el DNS hacia pods: con las
  políticas activas, ningún nombre se resuelve y `migrate` nunca se conecta. Crea una NetworkPolicy para los pods del chart que permita el puerto 53, UDP y TCP, hacia
  [la dirección del DNS del clúster](https://docs.aws.amazon.com/eks/latest/userguide/auto-net-pol.html). Esto viene de la documentación: no se probó.
- **Entrar a RDS con IAM no funciona aquí.** La contraseña es
  [un token que dura 15 minutos](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html), y la API lee `DATABASE_URL` una sola vez, cuando arranca.
- Si cambias el código y un pod pasa a necesitar un rol, dale uno con `serviceAccount` y EKS Pod Identity. Su agente responde en
  [`169.254.170.23`](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-agent-setup.html), puerto 80, que la política del chart bloquea a propósito: agrega una NetworkPolicy que permita solo esa dirección.

## Cuando no funciona

| Lo que ves | Dónde mirar |
|---|---|
| Los pods se quedan en `Init`, y el log de `migrate` tiene `Database not ready yet` cada 6 segundos | Nadie responde: una de las dos puertas del paso 2, casi siempre el security group de la instancia |
| Lo mismo, cada segundo | El servidor responde y rechaza: el usuario, la contraseña, la CA en `dum-database-ca`, o una URL con otro nombre que no es el del endpoint |
| `the URL in the Secret ... is not of ...` | `database.engine` dice una base de datos y la URL dice otra |
| Los pods se quedan en `ImagePullBackOff` | Los nodos no tienen camino a GHCR, o el paquete es privado: consulta `imagePullSecrets` |
| Se acepta cualquier contraseña, con una advertencia en el log | No hay salida a internet por el 443, o `allowHttpsEgress` está desactivado |
| Funciona un momento cuando el pod arranca y después deja de hacerlo | Las políticas llegaron al nodo: una de las reglas del pod no coincide, casi siempre `externalDatabase.cidrs` |

## Los límites

- **Un primario hace todo.** Cada lectura y cada escritura van a él: no se usa una réplica de lectura.
- **Conexiones:** cada pod abre hasta 10, y las migraciones una más. RDS [limita el total según la memoria](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html): un
  `db.t3.micro` con MySQL acepta unas 60, que son cinco pods y no diez.
- **RDS Proxy nunca se probó.** Las dos API definen opciones en cada conexión, y eso es
  [lo que fija una conexión](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-pinning.html) a su cliente, así que ayudaría poco.
- **Un failover** es un momento sin base de datos: las solicitudes fallan, `/health/ready` saca los pods de servicio, y vuelven por su cuenta.
