# Infraestrutura

[English](infrastructure.md) · **Português (Brasil)** · [Español (Latinoamérica)](infrastructure.es-419.md)

O que existe para testar o chart num cluster de verdade, para apertar a rede dele e para cuidar deste repositório no GitHub. Quem só quer usar a API não precisa de nada daqui.

- [Um cluster de teste](#um-cluster-de-teste-infralocal) · [Checagem das regras de rede](#checagem-das-regras-de-rede)
- [Como apertar a saída da API](#como-apertar-a-saída-da-api) · [Configurações do GitHub](#configurações-do-github-infragithub)

Precisa do HashiCorp Terraform 1.9 ou mais novo. As versões dos providers são fixadas e os arquivos `.terraform.lock.hcl` vão para o repositório; o state
não vai. O CI roda `terraform fmt -check` e `terraform validate` em todo push, sem aplicar nada.

## Um cluster de teste (`infra/local/`)

Um cluster [kind](https://kind.sigs.k8s.io/) descartável, para testar o chart Helm e principalmente as NetworkPolicies dele. Quem o usa é a
[checagem](#checagem-das-regras-de-rede) abaixo. São duas stacks, porque os providers do
Kubernetes e do Helm se conectam ao cluster já no plan, então ele precisa existir antes:

- `infra/local/cluster/`: cria o cluster kind e carrega nele as imagens geradas localmente, pelo CLI
  do kind (`terraform_data`, sem provider de terceiros: para carregar uma imagem, o CLI é necessário
  de qualquer jeito). O plugin de rede padrão do kind, o kindnet, aplica NetworkPolicy, então não
  precisa de Calico.
- `infra/local/app/`: instala o `charts/dummy-user-manager` com `helm_release`, e o chart continua
  sendo a única fonte da verdade. Ele cria o namespace (Pod Security `restricted`) e os Secrets que
  o chart lê: um `JWT_SECRET_KEY` de teste gerado na hora e um admin de teste com senha gerada, e,
  conforme o `database_mode`, uma senha do banco gerada (`local`, o StatefulSet do chart) ou
  o `external_database_url`, marcado como sensível (`external`, com a `external_database_ca` e os
  `external_database_cidrs`). `api_implementation`, `database_engine` e `mcp_enabled` escolhem o resto. As
  imagens são as locais, nunca baixadas.

O state guarda os segredos gerados: não o compartilhe.

## Checagem das regras de rede

O `scripts/k8s_netpol_check.sh` (precisa de Docker, kind, kubectl, Terraform e OpenSSL) gera as três imagens, cria
o cluster com o `infra/local/` e sobe um PostgreSQL e um MySQL fora dele, que só aceitam TLS. Depois instala o chart
uma vez para cada API, banco e lugar, sempre com o servidor MCP, e o testa de dentro do cluster, mostrando
PASS ou FAIL para cada checagem:

- **API:** ela responde na porta 8000 e em nenhuma outra. Ela alcança o DNS, o banco dela e HTTPS em endereços públicos. A porta
  80 da internet, outro servidor DNS, outros pods, o servidor MCP, a API do Kubernetes, os metadados da nuvem e
  outro servidor na porta do banco ficam bloqueados.
- **Banco (modo local):** só os pods da API chegam nele. Ficam bloqueados um pod no mesmo namespace, o servidor MCP e um pod
  em outro namespace com os mesmos labels da API. O banco em si não alcança nada.
- **Servidor MCP:** ele responde na porta 8001, e só alcança o DNS e a API.
- **Modo externo:** por TLS, com o certificado e o nome do servidor verificados, e nenhum banco no cluster.
- **Ponta a ponta:** o admin de teste faz login, e criar um usuário com `Password1!` (uma senha
  vazada) dá 422 e com uma senha forte aleatória dá 201, ou seja, a checagem de senhas vazadas
  passa pela policy. Depois, um usuário é alterado seis vezes pelo servidor MCP, com uma pergunta em cada uma, e
  qualquer uma das réplicas recebe a resposta.
- **Controle negativo:** as NetworkPolicies são apagadas e o tráfego bloqueado passa a funcionar,
  o que prova que são as policies que bloqueiam. O endereço de metadados fica de fora aí: num host
  kind local, nada responde nele, com ou sem a policy.

```bash
scripts/k8s_netpol_check.sh                        # as 8 combinações, em uns 17 minutos
scripts/k8s_netpol_check.sh go-mysql-external      # ou só algumas
scripts/k8s_netpol_check.sh --ip-family dual       # num cluster com IPv4 e IPv6, ou ipv6 sozinho
```

Tudo o que ele criou é removido no final, mesmo quando
uma checagem falha, e ele nunca toca no seu kubeconfig. Como precisa de internet, não roda em todo push: rode
antes de uma release e depois de mexer no `charts/` ou no `infra/`, localmente ou pelo workflow
**Network policy check** (manual, `workflow_dispatch`). Com `ipv6`, a máquina precisa de uma conexão IPv6.

## Como apertar a saída da API

A NetworkPolicy do chart libera a porta 443 de qualquer endereço público, porque a checagem de senhas vazadas precisa dela e uma NetworkPolicy comum não filtra por nome.
Ficam de fora as faixas privadas e os metadados da nuvem, em `networkPolicy.httpsExcept` e, no IPv6, `networkPolicy.httpsExceptIPv6`. Com `BREACHED_PASSWORD_CHECK=off`, a regra nem existe.

Para deixar só o `api.pwnedpasswords.com` (ou o nome de um banco gerenciado):

1. Use um plugin de rede que filtre por nome, como o Cilium, ou um proxy de saída (a API respeita o `HTTPS_PROXY`).
2. Defina `networkPolicy.allowHttpsEgress=false`, para tirar a regra larga do chart. Sem isso ela continua valendo, porque as liberações de várias políticas se somam.

Com o Cilium, por exemplo:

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

## Configurações do GitHub (`infra/github/`)

O próprio repositório é configurado em código: descrição, homepage, topics, visibilidade, a marca
de template, os recursos (issues, projects, wiki, discussions), os métodos de merge e as mensagens
de commit deles, apagar a branch depois do merge, as atualizações de segurança e os avisos de vulnerabilidade do
Dependabot, o secret scanning e a push protection, o token padrão dos workflows só de leitura e o
ruleset `protect-main` na branch padrão: mudanças só por pull request, o check `ci-ok` precisa
passar (informado pelo GitHub Actions), sem force push e sem apagar a branch.
[Ninguém pode passar por cima dele](adr/0013-nobody-bypasses-the-main-branch.pt-BR.md), nem o mantenedor. O GitHub Pages também está aqui, e só uma tag `v*`
pode publicar o site. O `ci-ok` é um job do `ci.yml` que espera todos os outros checks e falha se algum deles não deu
certo, então o check obrigatório mantém o nome quando a matriz de Python muda.

Tudo isso já existia antes do código: blocos `import` trazem tudo para o state, e o primeiro plan
não muda nada que não deva mudar. O repositório nunca é criado nem destruído aqui
(`prevent_destroy`). O provider não consegue gerenciar o private vulnerability reporting: ele
continua sendo uma configuração na interface do GitHub (ligada neste repositório).

Os valores ficam no `infra/github/terraform.tfvars`. O token vem só do ambiente: o `GITHUB_TOKEN`
ou, quando ele não está definido, o do GitHub CLI (`gh auth token`), que basta para um plan. Para o
`apply`, use um
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
com acesso **só a este repositório**, validade curta e estas permissões de repositório:

| Permissão | Acesso | Para quê |
|---|---|---|
| `Administration` | `Read and write` | Configurações, topics, recursos de segurança, permissões dos workflows e rulesets |
| `Pages` | `Read and write` | Onde o site é publicado |
| `Actions` | `Read-only` | Ler o environment do site |
| `Metadata` | `Read-only` | Obrigatória em todo token |

Aplicar é uma ação do mantenedor, depois de ler o plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # leia cada linha
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # o token fine-grained, sem eco (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

O state fica local e é ignorado pelo git (`*.tfstate`, `*.tfplan`); ele não guarda segredo, mas
também não é compartilhado, então aplique de uma máquina só, ou leve-o para um backend remoto. Uma
mudança feita na interface do GitHub aparece no próximo plan como drift. Aqui o CI só roda
`terraform fmt -check` e `terraform validate`: sem plan e sem token.
