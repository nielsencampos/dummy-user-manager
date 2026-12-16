# Infraestructura

[English](infrastructure.md) · [Português (Brasil)](infrastructure.pt-BR.md) · **Español (Latinoamérica)**

Lo que hay para probar el chart en un clúster de verdad, para ajustar su red y para cuidar este repositorio en GitHub. Si solo quieres usar la API, no necesitas nada de aquí.

- [Un clúster de prueba](#un-clúster-de-prueba-infralocal) · [Verificación de las políticas de red](#verificación-de-las-políticas-de-red)
- [Cómo ajustar la salida de la API](#cómo-ajustar-la-salida-de-la-api) · [Configuración de GitHub](#configuración-de-github-infragithub)

El Terraform es el de HashiCorp, 1.9 o posterior. Las versiones de los providers están fijadas y los archivos `.terraform.lock.hcl` están en el repositorio; el state
no. El CI ejecuta `terraform fmt -check` y `terraform validate` en cada push, sin aplicar nada.

## Un clúster de prueba (`infra/local/`)

Un clúster desechable de [kind](https://kind.sigs.k8s.io/), para probar el chart de Helm y, sobre todo, sus NetworkPolicies. Quien lo usa es la
[verificación](#verificación-de-las-políticas-de-red) de abajo. Son dos stacks, porque los providers de Kubernetes y de Helm se
conectan al clúster durante el plan, así que debe existir antes:

- `infra/local/cluster/`: crea el clúster de kind y carga en él las imágenes construidas localmente,
  mediante la CLI de kind (`terraform_data`, sin providers de terceros: cargar una imagen necesita la
  CLI de todos modos). El plugin de red por defecto de kind, kindnet, aplica las NetworkPolicies, así
  que no hace falta Calico.
- `infra/local/app/`: instala `charts/dummy-user-manager` con `helm_release`, así que el chart sigue
  siendo la única fuente de verdad. Crea el namespace (Pod Security `restricted`) y los Secrets que
  lee el chart: una `JWT_SECRET_KEY` de prueba generada y un admin de prueba con una contraseña
  generada y, según `database_mode`, una contraseña de la base de datos generada (`local`, el StatefulSet
  del chart) o la variable sensible `external_database_url` (`external`, con `external_database_ca` y
  `external_database_cidrs`). `api_implementation`, `database_engine` y `mcp_enabled` eligen el resto. Las
  imágenes son las locales y nunca se descargan.

El state contiene los secretos generados: no lo compartas.

## Verificación de las políticas de red

`scripts/k8s_netpol_check.sh` (requiere Docker, kind, kubectl, Terraform y OpenSSL) construye las tres imágenes, crea
el clúster con `infra/local/` e inicia un PostgreSQL y un MySQL fuera de él, que solo aceptan TLS. Después instala el chart
una vez por cada API, base de datos y lugar, siempre con el servidor MCP, y lo prueba desde adentro del clúster, con
PASS o FAIL para cada verificación:

- **API:** responde en el puerto 8000 y en ningún otro. Llega al DNS, a su base de datos y a HTTPS en direcciones públicas. Están
  bloqueados el puerto 80 de internet, otro servidor DNS, otros pods, el servidor MCP, la API de Kubernetes, los metadatos de la nube y
  otro servidor en el puerto de la base de datos.
- **Base de datos (modo local):** solo los pods de la API llegan a ella. Están bloqueados un pod en el mismo namespace, el servidor MCP y un pod
  en otro namespace con los mismos labels de la API. La base de datos en sí no llega a nada.
- **Servidor MCP:** responde en el puerto 8001, y solo llega al DNS y a la API.
- **Modo externo:** por TLS, con el certificado y el nombre del servidor verificados, y ninguna base de datos en el clúster.
- **De punta a punta:** el admin de prueba inicia sesión, y crear un usuario con `Password1!` (una
  contraseña filtrada) da 422 y con una aleatoria y fuerte da 201, así que la verificación de
  contraseñas filtradas pasa a través de la política. Después se cambia un usuario seis veces a través del servidor MCP, con una pregunta cada vez, y
  cualquiera de sus réplicas recibe la respuesta.
- **Control negativo:** se borran las NetworkPolicies y el tráfico bloqueado ahora pasa, lo que
  demuestra que son las políticas las que lo bloquean. Ahí se omite la dirección de metadatos: en un
  host local de kind nada responde en ella, con o sin la política.

```bash
scripts/k8s_netpol_check.sh                        # las 8 combinaciones, en unos 17 minutos
scripts/k8s_netpol_check.sh go-mysql-external      # o solo algunas
scripts/k8s_netpol_check.sh --ip-family dual       # en un clúster con IPv4 e IPv6, o ipv6 solo
```

Todo lo que creó se elimina al final, también cuando
falla una verificación, y nunca toca tu kubeconfig. Necesita acceso a internet, así que no forma parte de
cada push: ejecútalo antes de un release y después de cambiar `charts/` o `infra/`, en tu máquina o
con el workflow **Network policy check** (manual, `workflow_dispatch`). Con `ipv6`, la máquina necesita una conexión IPv6.

## Cómo ajustar la salida de la API

La NetworkPolicy del chart abre el puerto 443 de cualquier dirección pública, porque la verificación de contraseñas filtradas lo necesita y una NetworkPolicy común no puede filtrar por nombre.
Quedan afuera los rangos privados y los metadatos de la nube, en `networkPolicy.httpsExcept` y, para IPv6, `networkPolicy.httpsExceptIPv6`. Con `BREACHED_PASSWORD_CHECK=off`, la regla ni siquiera existe.

Para dejar solo `api.pwnedpasswords.com` (o el nombre de una base de datos administrada):

1. Usa un plugin de red que filtre por nombre, como Cilium, o un proxy de salida (la API respeta `HTTPS_PROXY`).
2. Define `networkPolicy.allowHttpsEgress=false`, para quitar la regla amplia del chart. Sin esto sigue valiendo, porque lo que permiten varias políticas se suma.

Con Cilium, por ejemplo:

```yaml
apiVersion: cilium.io/v2
kind: CiliumNetworkPolicy
metadata:
  name: dummy-user-manager-egress
spec:
  endpointSelector:
    matchLabels:
      app.kubernetes.io/instance: dummy-user-manager
      app.kubernetes.io/component: api
  egress:
    - toEndpoints:
        - matchLabels:
            k8s:io.kubernetes.pod.namespace: kube-system
            k8s-app: kube-dns
      toPorts:
        - ports:
            - port: "53"
              protocol: ANY
          rules:
            dns:
              - matchName: api.pwnedpasswords.com
    - toFQDNs:
        - matchName: api.pwnedpasswords.com
      toPorts:
        - ports:
            - port: "443"
              protocol: TCP
```

## Configuración de GitHub (`infra/github/`)

El propio repositorio se configura con código: descripción, página web, topics, visibilidad, la
marca de plantilla, funciones (issues, projects, wiki, discussions), métodos de merge y sus mensajes
de commit, borrado de branches después del merge, alertas y actualizaciones de seguridad de
Dependabot, secret scanning y push protection, el token por defecto de solo lectura de los workflows
y el ruleset `protect-main` en el branch por defecto: cambios solo mediante un pull request, la
verificación `ci-ok` debe pasar (reportada por GitHub Actions), sin force push, sin eliminación.
[Nadie puede pasar por encima](adr/0013-nobody-bypasses-the-main-branch.es-419.md), ni siquiera quien mantiene el proyecto. GitHub Pages también está
aquí, y solo un tag `v*` puede publicar el sitio. `ci-ok` es un job de `ci.yml` que espera a todas las demás verificaciones y falla si alguna
no terminó bien, así que la verificación obligatoria conserva su nombre cuando cambia la matriz de
Python.

Todo existía antes que el código: los bloques `import` lo traen al state, y el primer plan no cambia
nada que no deba cambiar. Aquí el repositorio nunca se crea ni se destruye (`prevent_destroy`). El
provider no puede gestionar private vulnerability reporting: sigue siendo una opción de la interfaz
de GitHub (activada en este repositorio).

Los valores están en `infra/github/terraform.tfvars`. El token viene solo del entorno:
`GITHUB_TOKEN` o, cuando no está definida, el de la CLI de GitHub (`gh auth token`), que alcanza para
un plan. Para `apply`, usa un
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
con acceso **solo a este repositorio**, un vencimiento corto y estos permisos de repositorio:

| Permiso | Acceso | Por qué |
|---|---|---|
| `Administration` | `Read and write` | Configuración, topics, funciones de seguridad, permisos de los workflows y rulesets |
| `Pages` | `Read and write` | Dónde se publica el sitio |
| `Actions` | `Read-only` | Leer el environment del sitio |
| `Metadata` | `Read-only` | Obligatorio para todo token |

Aplicar es tarea de quien mantiene el proyecto, después de leer el plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # lee cada línea
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # el token fine-grained, sin mostrarlo (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

El state se queda en tu máquina y git lo ignora (`*.tfstate`, `*.tfplan`); no contiene ningún secreto,
pero tampoco se comparte, así que aplica desde una sola máquina o muévelo a un backend remoto. Un
cambio hecho en la interfaz de GitHub aparece en el siguiente plan como drift. Aquí el CI solo
ejecuta `terraform fmt -check` y `terraform validate`: sin plan, sin token.
