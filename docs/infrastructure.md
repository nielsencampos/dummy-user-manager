# Infrastructure

**English** · [Português (Brasil)](infrastructure.pt-BR.md) · [Español (Latinoamérica)](infrastructure.es-419.md)

What there is to test the chart on a real cluster, to tighten its network and to look after this repository on GitHub. If you only want to use the API, you need nothing from here.

- [A test cluster](#a-test-cluster-infralocal) · [Network policy check](#network-policy-check)
- [Tighten what the API can reach](#tighten-what-the-api-can-reach) · [GitHub settings](#github-settings-infragithub)

It is HashiCorp's Terraform, 1.9 or later. Provider versions are pinned and the `.terraform.lock.hcl` files are committed; the state
is not. CI runs `terraform fmt -check` and `terraform validate` on every push, without applying anything.

## A test cluster (`infra/local/`)

A throwaway [kind](https://kind.sigs.k8s.io/) cluster, to test the Helm chart and above all its NetworkPolicies. The [check](#network-policy-check)
below is what uses it. It is split in two stacks, because the Kubernetes and Helm
providers connect to the cluster while planning, so it must exist first:

- `infra/local/cluster/`: creates the kind cluster and loads the locally built images into it, through
  the kind CLI (`terraform_data`, no third-party provider: loading an image needs the CLI anyway).
  The default network plugin of kind, kindnet, enforces NetworkPolicy, so no Calico is needed.
- `infra/local/app/`: installs `charts/dummy-user-manager` with `helm_release`, so the chart stays
  the single source of truth. It creates the namespace (Pod Security `restricted`) and the
  Secrets the chart reads: a generated test `JWT_SECRET_KEY` and a test admin with a generated
  password, and, by `database_mode`, a generated database password (`local`, the chart's
  StatefulSet) or the sensitive `external_database_url` (`external`, with `external_database_ca` and
  `external_database_cidrs`). `api_implementation`, `database_engine` and `mcp_enabled` make the other choices. The
  images are the local ones, never pulled.

The state holds the generated secrets: do not share it.

## Network policy check

`scripts/k8s_netpol_check.sh` (needs Docker, kind, kubectl, Terraform and OpenSSL) builds the three images, creates
the cluster with `infra/local/` and starts a PostgreSQL and a MySQL outside it, which only take TLS. Then it installs the
chart once for each API, database and place, always with the MCP server, and tests it from inside the cluster, printing
PASS or FAIL for each check:

- **API:** it answers on port 8000 and nowhere else. It reaches DNS, its database and HTTPS on public addresses. Port
  80 of the internet, another DNS server, other pods, the MCP server, the Kubernetes API, the cloud's metadata and
  another server on the database's port are blocked.
- **Database (local mode):** only the API's pods reach it. Blocked: a pod in the same namespace, the MCP server, and a pod
  in another namespace with the API's own labels. The database itself reaches nothing.
- **MCP server:** it answers on port 8001, and reaches only DNS and the API.
- **External mode:** over TLS, with the server's certificate and name checked, and no database in the cluster.
- **End to end:** the test admin logs in, and creating a user with `Password1!` (a breached
  password) gives 422 and with a strong random one 201, so the breached password check goes
  through the policy. Then a user is changed six times through the MCP server, with a question each time, and either
  of its replicas takes the answer.
- **Negative control:** the NetworkPolicies are deleted, and the blocked traffic now goes
  through, which proves the policies are what block it. The metadata address is skipped there: on
  a local kind host nothing answers on it, with or without the policy.

```bash
scripts/k8s_netpol_check.sh                        # the 8 combinations, in about 17 minutes
scripts/k8s_netpol_check.sh go-mysql-external      # or some of them
scripts/k8s_netpol_check.sh --ip-family dual       # on a cluster with IPv4 and IPv6, or ipv6 alone
```

Everything it created is removed at the end, also when a
check fails, and it never touches your kubeconfig. It needs internet access, so it is not part of every push:
run it before a release and after changing `charts/` or `infra/`, locally or through the
**Network policy check** workflow (manual, `workflow_dispatch`). With `ipv6`, the machine needs an IPv6 connection.

## Tighten what the API can reach

The chart's NetworkPolicy opens port 443 of any public address, since the breached password check needs it and a plain NetworkPolicy cannot filter by name.
The private ranges and the cloud's metadata are left out, in `networkPolicy.httpsExcept` and, for IPv6, `networkPolicy.httpsExceptIPv6`. With `BREACHED_PASSWORD_CHECK=off`, the rule does not even exist.

To leave only `api.pwnedpasswords.com` (or the name of a managed database):

1. Use a network plugin that filters by name, such as Cilium, or an egress proxy (the API honors `HTTPS_PROXY`).
2. Set `networkPolicy.allowHttpsEgress=false`, to drop the chart's broad rule. Without this it still counts, since what several policies allow adds up.

With Cilium, for example:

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

## GitHub settings (`infra/github/`)

The repository itself is configured in code: description, homepage, topics, visibility, template
flag, features (issues, projects, wiki, discussions), merge methods and their commit messages,
deleting branches after merge, Dependabot alerts and security updates, secret scanning and push
protection, the read-only default token of workflows, and the `protect-main` ruleset on the default
branch: changes through a pull request only, the `ci-ok` check must pass (reported by GitHub
Actions), no force push, no deletion. [Nobody can bypass it](adr/0013-nobody-bypasses-the-main-branch.md), the maintainer included. GitHub
Pages is here too, and only a version tag (`v*`) may publish the site. `ci-ok` is a job of `ci.yml` that waits for every other check and fails if any of them
did not succeed, so the required check keeps its name when the Python matrix changes.

Everything was there before the code: `import` blocks bring it into the state, and the first plan
changes nothing that is not meant to change. The repository is never created nor destroyed here
(`prevent_destroy`). The provider cannot manage private vulnerability reporting: it stays a
setting in the GitHub UI (on in this repository).

The values live in `infra/github/terraform.tfvars`. The token comes from the environment only:
`GITHUB_TOKEN`, or, when it is not set, the GitHub CLI's (`gh auth token`), which is enough for a
plan. For `apply`, use a
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
with access to **only this repository**, a short expiration, and these repository permissions:

| Permission | Access | Why |
|---|---|---|
| `Administration` | `Read and write` | Settings, topics, security features, workflow permissions and rulesets |
| `Pages` | `Read and write` | Where the site is published |
| `Actions` | `Read-only` | Reading the site's environment |
| `Metadata` | `Read-only` | Mandatory for every token |

Applying is the maintainer's action, after reading the plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # read every line
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # the fine-grained token, not echoed (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

The state stays local and is ignored by git (`*.tfstate`, `*.tfplan`); it holds no secret, but it
is not shared either, so apply from one machine, or move it to a remote backend. A change made in
the GitHub UI shows up in the next plan as drift. CI only runs `terraform fmt -check` and
`terraform validate` here: no plan, no token.
