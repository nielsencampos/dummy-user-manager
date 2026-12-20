# EKS and RDS

**English** · [Português (Brasil)](eks-rds.pt-BR.md) · [Español (Latinoamérica)](eks-rds.es-419.md)

How to run the Helm chart on Amazon EKS with its database on Amazon RDS, either API and either database. It is the example of an
[external database](../README.md#external-database-databasemodeexternal) in a managed cloud.

> **What was tested:** the chart was tested on [kind](https://kind.sigs.k8s.io/), with databases outside the cluster over TLS, and **not on
> EKS nor with RDS**. What this page says about AWS comes from its documentation, read on 2026-12-16 and linked at each point. Try it in an account of your own
> before you count on it.

It shows what this project needs, and not how to create a VPC, a cluster or an instance.

## The versions

| Database | On RDS | Tested here |
|---|---|---|
| MySQL | [9.7.4](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/MySQL.Concepts.VersionMgmt.html) | 9.7.4, the same |
| PostgreSQL | [Up to 18](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html) | 19. The tests also passed once on 18.7, but nothing repeats them there |

MySQL 8.4 and older versions were never tried.

## 1. Turn on the network policies

The chart creates a NetworkPolicy for each pod, and the network plugin of EKS, the Amazon VPC CNI, enforces them only when
[an option of its add-on is on](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html). When it is off they block
nothing, and nothing says so.

```bash
# It replaces the whole configuration of the add-on: if yours has one, add this key to it
aws eks update-addon --cluster-name <cluster> --addon-name vpc-cni \
  --resolve-conflicts PRESERVE --configuration-values '{"enableNetworkPolicy": "true"}'
```

- They hold on [Linux nodes of EC2 only](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy.html), not on Fargate nor on Windows.
- A new pod [accepts and sends anything](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) for a moment, until its
  policies reach the node.
- An IPv4 cluster ignores the IPv6 rules, and the other way around. Nothing to change in the chart.

[Step 5](#5-prove-that-the-policies-work) proves that they work.

## 2. The way to the database

Two doors have to open, and both are closed at first. If either one stays closed, nothing refuses the connection: it just
waits until it times out.

1. **The security group of the instance** lets the cluster in, on 5432 or 3306. As the source, use
   [another security group](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Overview.RDSSecurityGroups.html), the one of the nodes: a managed node group
   has the [cluster's](https://docs.aws.amazon.com/eks/latest/userguide/sec-group-reqs.html). From another VPC, such as a peered one, the instance sees
   [the address of the node](https://docs.aws.amazon.com/eks/latest/userguide/external-snat.html) and not the pod's.
2. **The NetworkPolicy of the API** lets it out, to `externalDatabase.cidrs`. Use the ranges of the subnets in the instance's subnet group, all of them, and never the address of the
   instance, which [changes in a failover](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html).

Keep the instance private, with no public access. Never open either door to `0.0.0.0/0`.

Then give the API a user of its own, and not the master one. Connect from somewhere inside the VPC, and choose a password in letters and digits:

```sql
-- PostgreSQL. \password asks for it and does not show it
CREATE ROLE dum LOGIN;
\password dum
GRANT dum TO CURRENT_USER;
CREATE DATABASE dummy_user_manager OWNER dum;

-- MySQL
CREATE DATABASE dummy_user_manager;
CREATE USER 'dum'@'%' IDENTIFIED BY '<password>';
GRANT ALL ON dummy_user_manager.* TO 'dum'@'%';
```

## 3. The Secrets

The namespace and the Secret `dum-api` are the ones in [Run on Kubernetes](../README.md#run-on-kubernetes). The database needs two more: the URL, with the endpoint's
name, and the [certificates of RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html).

```bash
# url.env has one line (or mysql:// and 3306):
#   database-url=postgresql://dum:<password>@<instance>.<id>.<region>.rds.amazonaws.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env

curl -fsSLo rds-ca.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=rds-ca.pem
```

Use the endpoint as RDS gives it: the certificate has that name, and one of your own in front of it would not match.

To keep the passwords in AWS Secrets Manager, something has to bring them into these Kubernetes Secrets, such as the External Secrets
operator. The chart only reads the Secrets, so it does not matter who writes them. That path was not tried.

## 4. Install

```bash
helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --wait \
  --set auth.existingSecret=dum-api \
  --set api.implementation=go \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.0.1.0/24,10.0.2.0/24}'
```

The nodes download the images from GHCR, and the breached password check goes to `api.pwnedpasswords.com`: private subnets need a NAT gateway for both.
Without it the check accepts every password, with a warning in the log.

## 5. Prove that the policies work

From inside a pod of the API, with its own network, this tries to reach port 80 of a public address. The policy allows only 443:

```bash
pod=$(kubectl -n dummy-user-manager get pod -o name \
  --selector app.kubernetes.io/component=api | head -n 1)
kubectl -n dummy-user-manager debug --quiet "$pod" --container=check-1 --profile=restricted \
  --image=ghcr.io/nielsencampos/dummy-user-manager:4.0.1 -- python -c "
import socket
try:
    socket.create_connection(('1.1.1.1', 80), 5)
    print('NOT enforced: the policies block nothing')
except OSError as error:
    print('Enforced:', error)"
sleep 10
kubectl -n dummy-user-manager logs "$pod" --container=check-1   # run it again with another name
```

With no way out to the internet at all, it also says `Enforced`. The breached password check tells the two apart, since it needs 443: creating a user with
`Password1!` has to give a 422.

## 6. Open it to the world

The chart exposes the API only inside the cluster. An ingress takes care of HTTPS, of the domain and of the limit of requests. On AWS that is often an Application
Load Balancer (ALB), which the [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/aws-load-balancer-controller.html) creates from
[an Ingress](https://docs.aws.amazon.com/eks/latest/userguide/alb-ingress.html) like this one:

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
    alb.ingress.kubernetes.io/certificate-arn: <the certificate, from ACM>
    alb.ingress.kubernetes.io/wafv2-acl-arn: <the web ACL with the limit of requests>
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

- **The limit of requests** is a [rate-based rule](https://docs.aws.amazon.com/waf/latest/developerguide/waf-rule-statement-type-rate-based.html) of AWS WAF. It
  matters most on `/auth/token`: see [Security](../README.md#security).
- **The MCP server** needs an Ingress of its own, to the Service `dummy-user-manager-mcp`, with its name in `mcp.allowedHosts` and its health check on
  `/health`. It refuses an unknown `Host`, so turn on
  [the preservation of that header](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html), which is off by default, and
  give a request more than its 60 seconds:

  ```yaml
  alb.ingress.kubernetes.io/load-balancer-attributes: routing.http.preserve_host_header.enabled=true,idle_timeout.timeout_seconds=75
  ```

## Who needs a role

The API, the migrations and the MCP server call nothing in AWS, so they need no role. What works around them does, and without its role
the error shows up far from the cause:

| Part | Needed when | Without its role |
|---|---|---|
| [AWS Load Balancer Controller](https://docs.aws.amazon.com/eks/latest/userguide/lbc-helm.html) | You use an ALB | The Ingress never gets an address. The reason is in the controller's log |
| [EBS CSI driver](https://docs.aws.amazon.com/eks/latest/userguide/ebs-csi.html) | `database.mode=local` only. With RDS it does not apply | The volume stays `Pending`, and the database's pod with it |
| External Secrets | The passwords are in Secrets Manager | The Secret is never created, and the pods stay in `CreateContainerConfigError` |

- [EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/automode.html) has the load balancing, the storage and the network policies built in. For `database.mode=local`, it
  still [needs a StorageClass](https://docs.aws.amazon.com/eks/latest/userguide/create-storage-class.html) that you create.
  Its DNS is [a service of each node](https://docs.aws.amazon.com/eks/latest/userguide/auto-networking.html), with no pods, and the chart's policies allow DNS only to pods: with the
  policies enforced, no name resolves and `migrate` never connects. Add a NetworkPolicy for the chart's pods that allows port 53, UDP and TCP, to
  [the cluster's DNS address](https://docs.aws.amazon.com/eks/latest/userguide/auto-net-pol.html). This comes from the documentation: it was not tried.
- **Logging in to RDS with IAM does not work here.** Its password is
  [a token that lasts 15 minutes](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html), and the API reads `DATABASE_URL` only once, when it starts.
- If you change the code so that a pod needs a role, give it one with `serviceAccount` and EKS Pod Identity. Its agent answers on
  [`169.254.170.23`](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-agent-setup.html), port 80, which the chart's policy blocks on purpose: add a NetworkPolicy that allows only that address.

## When it does not work

| What you see | Where to look |
|---|---|
| The pods stay in `Init`, and the log of `migrate` has `Database not ready yet` every 6 seconds | Nobody answers: one of the two doors in step 2, most often the security group of the instance |
| The same, every second | The server answers and refuses: the user, the password, the CA in `dum-database-ca`, or a URL with another name than the endpoint's |
| `the URL in the Secret ... is not of ...` | `database.engine` says one database and the URL another |
| The pods stay in `ImagePullBackOff` | The nodes have no way to GHCR, or the package is private: see `imagePullSecrets` |
| Every password is accepted, with a warning in the log | No way out to the internet on 443, or `allowHttpsEgress` is off |
| It works for a moment after a pod starts, and then stops | The policies reached the node: one of the pod's rules does not match, often `externalDatabase.cidrs` |

## The limits

- **One primary does everything.** Every read and every write go to it: a read replica is not used.
- **Connections:** each pod opens up to 10, and the migrations one more. RDS [limits them by memory](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html): on
  `db.t3.micro`, MySQL takes about 60, which is five pods and not ten.
- **RDS Proxy was never tried.** Both APIs set options on each connection, which is
  [what pins a connection](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-pinning.html) to its client, so it would help little.
- **A failover** is a moment without the database: the requests fail, `/health/ready` takes the pods out, and they come back by themselves.
