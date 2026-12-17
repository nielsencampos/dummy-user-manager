# EKS e RDS

[English](eks-rds.md) · **Português (Brasil)** · [Español (Latinoamérica)](eks-rds.es-419.md)

Como rodar o chart Helm no Amazon EKS com o banco no Amazon RDS, com qualquer uma das APIs e qualquer um dos bancos. É o exemplo de
[banco externo](../README.pt-BR.md#banco-externo-databasemodeexternal) numa nuvem gerenciada.

> **O que foi testado:** o chart foi testado no [kind](https://kind.sigs.k8s.io/), com bancos fora do cluster por TLS, e **não no
> EKS nem com o RDS**. O que esta página diz sobre a AWS vem da documentação dela, lida em 2026-12-16 e com link em cada ponto. Experimente numa conta sua
> antes de contar com isto.

Ela mostra o que este projeto precisa, e não como criar uma VPC, um cluster ou uma instância.

## As versões

| Banco | No RDS | Testado aqui |
|---|---|---|
| MySQL | [9.7.4](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/MySQL.Concepts.VersionMgmt.html) | 9.7.4, a mesma |
| PostgreSQL | [Até a 18](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html) | 19. Os testes também passaram uma vez na 18.7, mas nada os repete nela |

O MySQL 8.4 e as versões mais antigas nunca foram experimentados.

## 1. Ligue as políticas de rede

O chart cria uma NetworkPolicy para cada pod, e o plugin de rede do EKS, o Amazon VPC CNI, só as aplica quando
[uma opção do add-on dele está ligada](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html). Com ela desligada, as políticas não bloqueiam
nada, e nada avisa.

```bash
# Isto substitui toda a configuração do add-on: se o seu já tem uma, acrescente esta chave a ela
aws eks update-addon --cluster-name <cluster> --addon-name vpc-cni \
  --resolve-conflicts PRESERVE --configuration-values '{"enableNetworkPolicy": "true"}'
```

- Elas só valem em [nós Linux do EC2](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy.html), e não no Fargate nem no Windows.
- Um pod novo [aceita e envia qualquer coisa](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) por um instante, até as
  políticas dele chegarem ao nó.
- Um cluster IPv4 ignora as regras de IPv6, e vice-versa. Não há nada para mudar no chart.

O [passo 5](#5-prove-que-as-políticas-funcionam) prova que elas funcionam.

## 2. O caminho até o banco

Duas portas precisam abrir, e as duas começam fechadas. Se uma delas continuar fechada, nada recusa a conexão: ela só
espera até o tempo acabar.

1. **O security group da instância** deixa o cluster entrar, na 5432 ou na 3306. Como origem, use
   [outro security group](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Overview.RDSSecurityGroups.html), o dos nós: um managed node group
   tem o [do cluster](https://docs.aws.amazon.com/eks/latest/userguide/sec-group-reqs.html). A partir de outra VPC, como uma com peering, a instância vê
   [o endereço do nó](https://docs.aws.amazon.com/eks/latest/userguide/external-snat.html), e não o do pod.
2. **A NetworkPolicy da API** deixa ela sair, para os `externalDatabase.cidrs`. Use as faixas das sub-redes do subnet group da instância, todas elas, e nunca o endereço da
   instância, que [muda num failover](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html).

Mantenha a instância privada, sem acesso público. Nunca abra nenhuma das duas portas para `0.0.0.0/0`.

Depois, dê à API um usuário só dela, e não o master. Conecte de algum lugar dentro da VPC e escolha uma senha só com letras e dígitos:

```sql
-- PostgreSQL. O \password pergunta a senha e não a mostra
CREATE ROLE dum LOGIN;
\password dum
GRANT dum TO CURRENT_USER;
CREATE DATABASE dummy_user_manager OWNER dum;

-- MySQL
CREATE DATABASE dummy_user_manager;
CREATE USER 'dum'@'%' IDENTIFIED BY '<senha>';
GRANT ALL ON dummy_user_manager.* TO 'dum'@'%';
```

## 3. Os Secrets

O namespace e o Secret `dum-api` são os de [Rodando no Kubernetes](../README.pt-BR.md#rodando-no-kubernetes). O banco precisa de mais dois: a URL, com o nome do
endpoint, e os [certificados do RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html).

```bash
# O url.env tem uma linha (ou mysql:// e 3306):
#   database-url=postgresql://dum:<senha>@<instância>.<id>.<região>.rds.amazonaws.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env

curl -fsSLo rds-ca.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=rds-ca.pem
```

Use o endpoint como o RDS o dá: o certificado tem aquele nome, e um nome seu na frente dele não bateria.

Para guardar as senhas no AWS Secrets Manager, algo precisa trazê-las para estes Secrets do Kubernetes, como o operator External
Secrets. O chart só lê os Secrets, então não importa quem os grava. Esse caminho não foi experimentado.

## 4. Instale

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

Os nós baixam as imagens do GHCR, e a checagem de senhas vazadas vai para `api.pwnedpasswords.com`: sub-redes privadas precisam de um NAT gateway para os dois.
Sem ele, a checagem aceita qualquer senha, com um aviso no log.

## 5. Prove que as políticas funcionam

A partir de um pod da API, com a rede dele, isto tenta chegar à porta 80 de um endereço público. A política só libera a 443:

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
kubectl -n dummy-user-manager logs "$pod" --container=check-1   # rode de novo com outro nome
```

Sem nenhuma saída para a internet, ele também diz `Enforced`. A checagem de senhas vazadas separa os dois casos, já que precisa da 443: criar um usuário com
`Password1!` tem que dar um 422.

## 6. Abra para o mundo

O chart só expõe a API dentro do cluster. O HTTPS, o domínio e o limite de requisições são do ingress. Na AWS, ele costuma ser um Application
Load Balancer (ALB), que o [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/aws-load-balancer-controller.html) cria a partir de
[um Ingress](https://docs.aws.amazon.com/eks/latest/userguide/alb-ingress.html) como este:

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
    alb.ingress.kubernetes.io/certificate-arn: <o certificado, do ACM>
    alb.ingress.kubernetes.io/wafv2-acl-arn: <a web ACL com o limite de requisições>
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

- **O limite de requisições** é uma [regra baseada em taxa](https://docs.aws.amazon.com/waf/latest/developerguide/waf-rule-statement-type-rate-based.html) do AWS WAF. Ele
  importa mais no `/auth/token`: veja [Segurança](../README.pt-BR.md#segurança).
- **O servidor MCP** precisa de um Ingress só dele, para o Service `dummy-user-manager-mcp`, com o nome dele em `mcp.allowedHosts` e o `/health` como
  health check. Ele recusa um `Host` que não conhece, então ligue
  [a preservação desse cabeçalho](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html), que vem desligada, e
  dê a cada requisição mais do que os 60 segundos dela:

  ```yaml
  alb.ingress.kubernetes.io/load-balancer-attributes: routing.http.preserve_host_header.enabled=true,idle_timeout.timeout_seconds=75
  ```

## Quem precisa de uma role

A API, as migrations e o servidor MCP não chamam nada na AWS, então não precisam de role. O que trabalha em volta deles chama, e sem a role
o erro aparece longe da causa:

| Parte | Precisa quando | Sem a role |
|---|---|---|
| [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/lbc-helm.html) | Você usa um ALB | O Ingress nunca ganha um endereço. O motivo está no log do controller |
| [Driver CSI do EBS](https://docs.aws.amazon.com/eks/latest/userguide/ebs-csi.html) | Só com `database.mode=local`. Com o RDS, não se aplica | O volume fica em `Pending`, e o pod do banco junto |
| External Secrets | As senhas estão no Secrets Manager | O Secret nunca é criado, e os pods ficam em `CreateContainerConfigError` |

- O [EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/automode.html) já vem com o balanceamento, o armazenamento e as políticas de rede. Para o `database.mode=local`, ele
  ainda [precisa de uma StorageClass](https://docs.aws.amazon.com/eks/latest/userguide/create-storage-class.html) criada por você.
  O DNS dele é [um serviço de cada nó](https://docs.aws.amazon.com/eks/latest/userguide/auto-networking.html), sem pods, e as políticas do chart só liberam o DNS para pods: com as
  políticas valendo, nenhum nome é resolvido e o `migrate` nunca conecta. Crie uma NetworkPolicy para os pods do chart que libere a porta 53, UDP e TCP, para
  [o endereço do DNS do cluster](https://docs.aws.amazon.com/eks/latest/userguide/auto-net-pol.html). Isto vem da documentação: não foi testado.
- **Entrar no RDS com o IAM não funciona aqui.** A senha é
  [um token que dura 15 minutos](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html), e a API lê a `DATABASE_URL` uma vez só, quando sobe.
- Se você mudar o código e um pod passar a precisar de uma role, dê a ele uma com o `serviceAccount` e o EKS Pod Identity. O agente dele responde em
  [`169.254.170.23`](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-agent-setup.html), porta 80, que a política do chart bloqueia de propósito: crie uma NetworkPolicy que libere só esse endereço.

## Quando não funciona

| O que você vê | Onde olhar |
|---|---|
| Os pods ficam em `Init`, e o log do `migrate` tem `Database not ready yet` a cada 6 segundos | Ninguém responde: uma das duas portas do passo 2, quase sempre o security group da instância |
| O mesmo, a cada segundo | O servidor responde e recusa: o usuário, a senha, a CA em `dum-database-ca`, ou uma URL com outro nome que não o do endpoint |
| `the URL in the Secret ... is not of ...` | O `database.engine` diz um banco e a URL diz outro |
| Os pods ficam em `ImagePullBackOff` | Os nós não têm caminho até o GHCR, ou o pacote é privado: veja `imagePullSecrets` |
| Toda senha é aceita, com um aviso no log | Não há saída para a internet na 443, ou o `allowHttpsEgress` está desligado |
| Funciona por um instante quando o pod sobe e depois para | As políticas chegaram ao nó: uma das regras do pod não bate, quase sempre o `externalDatabase.cidrs` |

## Os limites

- **Um primário faz tudo.** Toda leitura e toda escrita vão para ele: uma réplica de leitura não é usada.
- **Conexões:** cada pod abre até 10, e as migrations mais uma. O RDS [limita o total pela memória](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html): um
  `db.t3.micro` com MySQL aceita cerca de 60, o que dá cinco pods, e não dez.
- **O RDS Proxy nunca foi experimentado.** As duas APIs definem opções em cada conexão, e é isso
  [que prende uma conexão](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-pinning.html) ao cliente dela, então ele ajudaria pouco.
- **Um failover** é um momento sem banco: as requisições falham, o `/health/ready` tira os pods do ar, e eles voltam sozinhos.
