#!/usr/bin/env bash
# Tests the Helm chart (charts/dummy-user-manager), above all its NetworkPolicies, on a throwaway kind
# cluster made by infra/local/ (Terraform): each API, on each database, in the cluster and outside it.
#
#   scripts/k8s_netpol_check.sh                                 # the 8 combinations
#   scripts/k8s_netpol_check.sh go-mysql-external               # some of them: API-DATABASE-MODE
#   scripts/k8s_netpol_check.sh --ip-family ipv6 [...]          # on a cluster with IPv6 only, or dual
#
# Builds the three images, creates the cluster, and starts three containers outside it, on kind's
# Docker network: a PostgreSQL and a MySQL that only take TLS, the "external" databases, and one that
# listens on the same ports and that nothing may reach. Then, for each combination, it installs the
# chart (infra/local/app) with the MCP server on, and prints PASS or FAIL for each check:
#
#   API         in only on 8000; out only to DNS, its database (and no other address on that port) and
#               HTTPS on public addresses. Blocked: port 80, other pods, the Kubernetes API, the cloud's
#               metadata, another DNS server;
#   database    (local) only the API pods reach it, and it reaches nothing. Blocked: a pod in the same
#               namespace, the MCP server, and a pod in another namespace with the API's own labels;
#   MCP         in only on 8001; out only to DNS and the API. Blocked: every database and the internet;
#   external    over TLS, with the server's certificate and name checked, and no database in the chart;
#   end to end  the admin logs in; a breached password gives 422 and a strong one 201, so the check gets
#               out through the policy; and a user is changed through the MCP server;
#   control     the NetworkPolicies are deleted and what was blocked now goes through, so it is the
#               policies that block it, not something else.
#
# Everything it created is removed at the end, also when a check fails. It uses its own kubeconfig and
# never yours. It needs docker, kind, kubectl, terraform, openssl and the internet. With --ip-family
# ipv6, this machine needs an IPv6 connection: the pods have no other.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_DIR="$ROOT/infra/local/cluster"
APP_DIR="$ROOT/infra/local/app"

CLUSTER_NAME="${CLUSTER_NAME:-dum-netpol-check}"
TAG="netpol-check"
IMAGE="dummy-user-manager:$TAG"
PROBE_IMAGE="dummy-user-manager-mcp:$TAG" # it has Python, httpx2 and the MCP client
IMAGES=("$IMAGE" "dummy-user-manager-go:$TAG" "$PROBE_IMAGE")
WORKSPACE="netpol-check" # own Terraform workspace: never touches a state you made by hand
NS="dummy-user-manager"
PROBE_NS="netpol-probe"
RELEASE="dummy-user-manager"
LABELS="app.kubernetes.io/name=dummy-user-manager,app.kubernetes.io/instance=$RELEASE"
# Outside the cluster, where their names resolve too.
POSTGRES="dum-netpol-postgresql"
MYSQL="dum-netpol-mysql"
OTHER="dum-netpol-other"
EXTRA_PORT=8081 # a second listener on every pod, which no policy lets anybody reach

IP_FAMILY=ipv4
if [ "${1:-}" = --ip-family ]; then
  IP_FAMILY="${2:-}"
  shift 2
fi
COMBINATIONS=("$@")
if [ "$#" -eq 0 ]; then
  COMBINATIONS=({python,go}-{postgresql,mysql}-{local,external})
fi
for combination in "ip-$IP_FAMILY" "${COMBINATIONS[@]}"; do
  if ! [[ $combination =~ ^(ip-(ipv4|ipv6|dual)|(python|go)-(postgresql|mysql)-(local|external))$ ]]; then
    echo "Unknown: $combination. See the top of this script." >&2
    exit 2
  fi
done
for tool in docker kind kubectl terraform openssl; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 2; }
done

WORK="$(mktemp -d)"
export KUBECONFIG="$WORK/kubeconfig"
FAILED=0
PROBE="$(cat "$ROOT/scripts/k8s_probe.py")"

log() { printf '\n==> %s (%ss)\n' "$*" "$SECONDS"; }
k() { kubectl --kubeconfig "$KUBECONFIG" "$@"; }
tf() { terraform -chdir="$1" "${@:2}"; }

# What Terraform needs, in the environment: the URL of a database has its password.
export TF_VAR_cluster_name="$CLUSTER_NAME" TF_VAR_ip_family="$IP_FAMILY" TF_VAR_kubeconfig_path="$KUBECONFIG"
export TF_VAR_context="kind-$CLUSTER_NAME" TF_VAR_image="$IMAGE" TF_VAR_mcp_enabled=true
export TF_VAR_release_name="$RELEASE" TF_VAR_namespace="$NS"

cleanup() {
  local status=$?
  set +e
  log "Cleaning up"
  # Deleting the cluster removes everything in it; the app state is dropped with its workspace.
  kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME" &&
    kind delete cluster --name "$CLUSTER_NAME" --kubeconfig "$KUBECONFIG"
  for dir in "$CLUSTER_DIR" "$APP_DIR"; do
    if [ -d "$dir/.terraform" ]; then
      tf "$dir" workspace select default >/dev/null 2>&1
      tf "$dir" workspace delete -force "$WORKSPACE" >/dev/null 2>&1
    fi
  done
  docker rm -f "$POSTGRES" "$MYSQL" "$OTHER" >/dev/null 2>&1
  docker image rm "${IMAGES[@]}" >/dev/null 2>&1
  rm -rf "$WORK"
  echo "Removed the cluster, the Terraform workspace $WORKSPACE, the containers and the images."
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# probe NS POD ARGS...: runs scripts/k8s_probe.py in the container `netpol` of a pod, with the checks on
# stdin, and shows each result under the combination's name.
probe() {
  local ns=$1 pod=$2 out code=0
  shift 2
  out=$(k -n "$ns" exec -i "$pod" -c netpol -- python -c "$PROBE" "$@" 2>"$WORK/stderr") || code=$?
  printf '%s\n' "$out" | sed -E "s/^(PASS|FAIL)  /\1  [$combination] /"
  if [ "$code" -ne 0 ]; then
    printf 'FAIL  [%s] the probe in %s broke: %s\n' "$combination" "$pod" "$(tail -n 3 "$WORK/stderr" | tr '\n' ' ')"
  fi
  if [ "$code" -ne 0 ] || grep -q '^FAIL' <<<"$out"; then
    FAILED=1
  fi
}

# same NAME EXPECTED FOUND: a check that is not a probe.
same() {
  if [ "$2" = "$3" ]; then
    printf 'PASS  [%s] %-70s %s\n' "$combination" "$1" "$3"
  else
    printf 'FAIL  [%s] %-70s expected %s, got %s\n' "$combination" "$1" "$2" "$3"
    FAILED=1
  fi
}

# attach POD: adds the probe's container to a running pod, with its network and so its policies. The Go
# image and the databases' have nothing to probe with. It also listens on EXTRA_PORT. The trap: what
# runs as process 1 ignores SIGTERM, and each pod would take 30 seconds to go.
attach() {
  k -n "$NS" debug --quiet "pod/$1" --container=netpol --profile=restricted \
    --image="$PROBE_IMAGE" --image-pull-policy=Never -- \
    sh -c "trap exit TERM; python -m http.server $EXTRA_PORT --bind :: -d /tmp & wait"
  for _ in $(seq 60); do
    k -n "$NS" exec "$1" -c netpol -- true 2>/dev/null && return
    sleep 0.5
  done
  echo "The probe did not start in $1" >&2
  return 1
}

# The image that the chart pins for a database.
image_of() {
  awk -v engine="$1:" '
    /^[^ #]/ { inside = ($1 == engine) }
    inside && $1 == "repository:" { repository = $2 }
    inside && $1 == "tag:" { tag = $2 }
    inside && $1 == "digest:" { printf "%s:%s@%s", repository, tag, $2; exit }
  ' "$ROOT/charts/dummy-user-manager/values.yaml"
}

address_of() { # CONTAINER FAMILY
  local field=IPAddress
  [ "$2" = ipv6 ] && field=GlobalIPv6Address
  docker inspect -f "{{(index .NetworkSettings.Networks \"kind\").$field}}" "$1"
}

log "Building the images"
docker build -q -f "$ROOT/docker/Dockerfile" -t "$IMAGE" "$ROOT"
docker build -q -f "$ROOT/docker/Dockerfile" --target mcp -t "$PROBE_IMAGE" "$ROOT"
docker build -q -f "$ROOT/docker/go.Dockerfile" -t "dummy-user-manager-go:$TAG" "$ROOT/go"
TF_VAR_images="{$(docker image inspect --format '"{{index .RepoTags 0}}"="{{.Id}}"' "${IMAGES[@]}" | paste -sd,)}"
export TF_VAR_images

log "Creating the kind cluster $CLUSTER_NAME, $IP_FAMILY (infra/local/cluster)"
tf "$CLUSTER_DIR" init -input=false >/dev/null
tf "$CLUSTER_DIR" workspace select -or-create "$WORKSPACE" >/dev/null
tf "$CLUSTER_DIR" apply -auto-approve -input=false >/dev/null
tf "$APP_DIR" init -input=false >/dev/null
tf "$APP_DIR" workspace select -or-create "$WORKSPACE" >/dev/null

log "Starting the databases outside the cluster"
docker rm -f "$POSTGRES" "$MYSQL" "$OTHER" >/dev/null 2>&1 || true
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=netpol-ca" \
  -keyout "$WORK/ca-key.pem" -out "$WORK/ca.pem" 2>/dev/null
for name in "$POSTGRES" "$MYSQL"; do
  openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=$name" -addext "subjectAltName=DNS:$name" \
    -addext "basicConstraints=critical,CA:FALSE" -CA "$WORK/ca.pem" -CAkey "$WORK/ca-key.pem" \
    -keyout "$WORK/$name-key.pem" -out "$WORK/$name.pem" 2>/dev/null
done
cat >"$WORK/postgresql.sh" <<EOF
install -m 600 /tls/$POSTGRES-key.pem "\$PGDATA/server.key"
install -m 600 /tls/$POSTGRES.pem "\$PGDATA/server.crt"
echo 'ssl = on' >> "\$PGDATA/postgresql.conf"
sed -i 's/^host /hostssl /' "\$PGDATA/pg_hba.conf"
EOF
chmod 755 "$WORK" && chmod 644 "$WORK"/*.pem "$WORK/postgresql.sh" # each server is another user
PASSWORD="$(openssl rand -hex 24)" # letters and digits: it goes into a URL
export POSTGRES_PASSWORD="$PASSWORD" MYSQL_PASSWORD="$PASSWORD" MYSQL_ROOT_PASSWORD="$PASSWORD"
docker run -d --name "$POSTGRES" --network kind -v "$WORK:/tls:ro" \
  -v "$WORK/postgresql.sh:/docker-entrypoint-initdb.d/tls.sh:ro" \
  -e POSTGRES_USER=dum -e POSTGRES_DB=dummy_user_manager -e POSTGRES_PASSWORD \
  "$(image_of postgresql)" >/dev/null
docker run -d --name "$MYSQL" --network kind -v "$WORK:/tls:ro" \
  -e MYSQL_USER=dum -e MYSQL_DATABASE=dummy_user_manager -e MYSQL_PASSWORD -e MYSQL_ROOT_PASSWORD \
  "$(image_of mysql)" --ssl-ca=/tls/ca.pem "--ssl-cert=/tls/$MYSQL.pem" "--ssl-key=/tls/$MYSQL-key.pem" \
  --require-secure-transport=ON >/dev/null
docker run -d --name "$OTHER" --network kind --user 0 "$PROBE_IMAGE" sh -c \
  "python -m http.server 5432 --bind :: -d /tmp & python -m http.server 3306 --bind :: -d /tmp & wait" >/dev/null

# count_users ENGINE: how many the database outside the cluster has; nothing while it starts.
count_users() {
  local query="SELECT count(*) FROM users"
  if [ "$1" = mysql ]; then
    docker exec -e MYSQL_PWD="" "$MYSQL" sh -c \
      "MYSQL_PWD=\$MYSQL_PASSWORD mysql -h 127.0.0.1 -udum dummy_user_manager -N -e '$query'" 2>/dev/null
  else
    docker exec "$POSTGRES" psql -h 127.0.0.1 -U dum -d dummy_user_manager -tAc "$query" 2>/dev/null
  fi
}

if [ "$IP_FAMILY" = ipv6 ]; then
  # kind's DNS asks the one of Docker, over IPv4, which these pods do not have: a public one
  # answers for the internet, and the names of the containers are written down.
  hosts="$(for name in "$POSTGRES" "$MYSQL"; do echo "$(address_of "$name" ipv6) $name"; done)"
  k -n kube-system get configmap coredns -o jsonpath='{.data.Corefile}' |
    awk -v hosts="$hosts" '
      /forward \. / { print "    hosts {\n" hosts "\n    fallthrough\n    }"; sub("/etc/resolv.conf", "2606:4700:4700::1111") }
      { print }' >"$WORK/Corefile"
  k -n kube-system create configmap coredns --from-file="$WORK/Corefile" --dry-run=client -o yaml |
    k -n kube-system replace -f - >/dev/null
  k -n kube-system rollout restart deployment/coredns >/dev/null
  k -n kube-system rollout status deployment/coredns --timeout=120s >/dev/null
fi

log "Starting the probe pod in the namespace $PROBE_NS"
# A pod with no NetworkPolicy, outside the release's namespace, that looks as much like the API as it
# can: the API's labels. It runs as root to listen on 443 too: the policy allows 443, but only to
# public addresses. And it answers on 53, where the policy allows only the cluster's DNS.
k create namespace "$PROBE_NS" >/dev/null
k -n "$PROBE_NS" apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: probe
  labels: { ${LABELS//=/: }, app.kubernetes.io/component: api }
spec:
  automountServiceAccountToken: false
  securityContext:
    runAsUser: 0
  containers:
    - name: netpol
      image: $PROBE_IMAGE
      imagePullPolicy: Never
      command: ["sh", "-c", "for p in 8080 443 53; do python -m http.server \$p --bind :: -d /tmp & done; wait"]
EOF
k -n "$PROBE_NS" wait --for=condition=Ready pod/probe --timeout=120s >/dev/null
mapfile -t PROBE_IPS < <(k -n "$PROBE_NS" get pod probe -o jsonpath='{range .status.podIPs[*]}{.ip}{"\n"}{end}')
KUBE_API_IP="$(k -n default get service kubernetes -o jsonpath='{.spec.clusterIP}')"
API_URL="http://$RELEASE.$NS.svc.cluster.local"
MCP_URL="http://$RELEASE-mcp.$NS.svc.cluster.local"
PUBLIC_IP=1.1.1.1 # a public DNS server, which also answers on 443
METADATA_IP=169.254.169.254
OTHER_IPS=("$(address_of "$OTHER" ipv4)")
if [ "$IP_FAMILY" != ipv4 ]; then
  OTHER_IPS+=("$(address_of "$OTHER" ipv6)")
fi
if [ "$IP_FAMILY" = ipv6 ]; then
  PUBLIC_IP=2606:4700:4700::1111
  METADATA_IP=fd00:ec2::254
  OTHER_IPS=("${OTHER_IPS[1]}")
fi

# deploy API ENGINE MODE: installs the chart through infra/local/app, and adds the probes.
deploy() {
  export TF_VAR_api_implementation=$1 TF_VAR_database_engine=$2 TF_VAR_database_mode=$3
  export TF_VAR_external_database_url="" TF_VAR_external_database_cidrs="[]" TF_VAR_external_database_ca=""
  if [ "$3" = external ]; then
    local host=$POSTGRES ip4 ip6
    [ "$2" = mysql ] && host=$MYSQL
    ip4="$(address_of "$host" ipv4)" ip6="$(address_of "$host" ipv6)"
    TF_VAR_external_database_url="$2://dum:$PASSWORD@$host:$PORT/dummy_user_manager"
    TF_VAR_external_database_cidrs="[\"$ip4/32\"${ip6:+, \"$ip6/128\"}]"
    TF_VAR_external_database_ca="$(cat "$WORK/ca.pem")"
  fi
  tf "$APP_DIR" apply -auto-approve -input=false >"$WORK/apply" ||
    { cat "$WORK/apply"; k -n "$NS" get pods; k -n "$NS" logs "deployment/$RELEASE" --all-containers --tail=20; return 1; }

  # A pod in the release's own namespace: that is not enough to reach a database.
  k -n "$NS" run probe --image="$PROBE_IMAGE" --image-pull-policy=Never --restart=Never --overrides='
    {"spec": {"automountServiceAccountToken": false,
      "securityContext": {"runAsNonRoot": true, "runAsUser": 1000, "seccompProfile": {"type": "RuntimeDefault"}},
      "containers": [{"name": "netpol", "image": "'"$PROBE_IMAGE"'", "imagePullPolicy": "Never",
        "command": ["sh", "-c", "trap exit TERM; sleep 86400 & wait"],
        "securityContext": {"allowPrivilegeEscalation": false, "capabilities": {"drop": ["ALL"]}}}]}}' >/dev/null
  API_POD="$(k -n "$NS" get pod -l "$LABELS,app.kubernetes.io/component=api" -o jsonpath='{.items[0].metadata.name}')"
  MCP_POD="$(k -n "$NS" get pod -l "$LABELS,app.kubernetes.io/component=mcp" -o jsonpath='{.items[0].metadata.name}')"
  attach "$API_POD"
  attach "$MCP_POD"
  if [ "$3" = local ]; then
    attach "$DB_HOST-0"
  fi
  k -n "$NS" wait --for=condition=Ready pod/probe --timeout=120s >/dev/null
  # On a dual cluster, a pod has an address of each family, and a policy has to hold on both.
  mapfile -t API_IPS < <(k -n "$NS" get pod "$API_POD" -o jsonpath='{range .status.podIPs[*]}{.ip}{"\n"}{end}')
  mapfile -t MCP_IPS < <(k -n "$NS" get pod "$MCP_POD" -o jsonpath='{range .status.podIPs[*]}{.ip}{"\n"}{end}')
}

# forbidden MODE EXPECTED: everything the policies must block, or `reach` without them.
forbidden() {
  local mode=$1 no=$2 ip
  {
    echo "$no|tcp|api.pwnedpasswords.com,80|API -> internet :80"
    echo "$no|tcp|$KUBE_API_IP,443|API -> Kubernetes API :443"
    echo "$no|tcp|$RELEASE-mcp.$NS.svc.cluster.local,80|API -> MCP server"
    echo "$no|udp|$PUBLIC_IP|API -> another DNS server (UDP)"
    for ip in "${PROBE_IPS[@]}"; do
      for port in 8080 443 53; do echo "$no|tcp|$ip,$port|API -> pod in another namespace $ip :$port"; done
    done
    for ip in "${OTHER_IPS[@]}"; do echo "$no|tcp|$ip,$PORT|API -> another database $ip :$PORT"; done
  } | probe "$NS" "$API_POD" check
  {
    echo "$no|tcp|api.pwnedpasswords.com,443|MCP -> internet :443"
    echo "$no|tcp|$KUBE_API_IP,443|MCP -> Kubernetes API :443"
    echo "$no|tcp|$DB_HOST,$PORT|MCP -> the database :$PORT"
    for ip in "${PROBE_IPS[@]}"; do echo "$no|tcp|$ip,8080|MCP -> pod in another namespace $ip :8080"; done
  } | probe "$NS" "$MCP_POD" check
  {
    for ip in "${API_IPS[@]}"; do echo "$no|tcp|$ip,$EXTRA_PORT|another namespace -> API $ip :$EXTRA_PORT"; done
    for ip in "${MCP_IPS[@]}"; do echo "$no|tcp|$ip,$EXTRA_PORT|another namespace -> MCP $ip :$EXTRA_PORT"; done
    if [ "$mode" = local ]; then
      echo "$no|tcp|$DB_HOST.$NS.svc.cluster.local,$PORT|another namespace, API's labels -> the database"
    fi
  } | probe "$PROBE_NS" probe check
  if [ "$mode" = local ]; then
    echo "$no|tcp|$DB_HOST,$PORT|same namespace, other labels -> the database" | probe "$NS" probe check
    {
      echo "$no|dns|api.pwnedpasswords.com|database -> DNS"
      echo "$no|tcp|$PUBLIC_IP,443|database -> internet :443"
      echo "$no|tcp|${API_IPS[0]},8000|database -> API"
    } | probe "$NS" "$DB_HOST-0" check
  fi
}

check_combination() {
  local api engine mode objects
  IFS=- read -r api engine mode <<<"$combination"
  PORT=5432 DB_HOST="$RELEASE-postgres"
  [ "$engine" = mysql ] && PORT=3306 DB_HOST="$RELEASE-mysql"

  log "[$combination] Installing the chart (infra/local/app)"
  deploy "$api" "$engine" "$mode"
  objects="$(k -n "$NS" get statefulset,pvc -o name | wc -l)"
  if [ "$mode" = external ]; then
    DB_HOST=$POSTGRES
    [ "$engine" = mysql ] && DB_HOST=$MYSQL
    same "chart: no database in the cluster" 0 "$objects"
  else
    same "chart: one StatefulSet and its volume" 2 "$objects"
  fi

  same "chart: PodDisruptionBudget, minAvailable" 1 "$(k -n "$NS" get pdb "$RELEASE" -o jsonpath='{.spec.minAvailable}')"

  log "[$combination] With the NetworkPolicies"
  {
    echo "reach|dns|api.pwnedpasswords.com|API -> DNS"
    echo "reach|tcp|$DB_HOST,$PORT|API -> the database :$PORT"
    echo "200|http|https://api.pwnedpasswords.com/range/00000|API -> https://api.pwnedpasswords.com"
    echo "block|tcp|$METADATA_IP,80|API -> cloud metadata $METADATA_IP :80"
  } | probe "$NS" "$API_POD" check
  {
    echo "reach|dns|api.pwnedpasswords.com|MCP -> DNS"
    echo "200|http|$API_URL/health|MCP -> API"
    echo "block|tcp|$METADATA_IP,80|MCP -> cloud metadata $METADATA_IP :80"
  } | probe "$NS" "$MCP_POD" check
  {
    echo "200|http|$API_URL/health/ready|another namespace -> API /health/ready"
    echo "200|http|$MCP_URL/health|another namespace -> MCP /health"
  } | probe "$PROBE_NS" probe check
  forbidden "$mode" block

  { tf "$APP_DIR" output -raw admin_email; echo; tf "$APP_DIR" output -raw admin_password; } |
    probe "$PROBE_NS" probe users "$API_URL" "$MCP_URL"
  if [ "$mode" = external ]; then
    # The users went to the database outside the cluster: the admin and the one just created.
    same "end to end: users in $DB_HOST" 2 "$(count_users "$engine")"
  fi

  log "[$combination] Control: without the NetworkPolicies"
  k -n "$NS" delete networkpolicy --all >/dev/null
  sleep 5
  forbidden "$mode" reach

  tf "$APP_DIR" destroy -auto-approve -input=false >/dev/null
  if [ "$mode" = external ]; then
    # Empty again, for the other API.
    if [ "$engine" = mysql ]; then
      docker exec "$MYSQL" sh -c "MYSQL_PWD=\$MYSQL_ROOT_PASSWORD mysql -e 'DROP DATABASE dummy_user_manager; CREATE DATABASE dummy_user_manager'"
    else
      docker exec "$POSTGRES" psql -q -U dum -d dummy_user_manager -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public' 2>/dev/null
    fi
  fi
}

for combination in "${COMBINATIONS[@]}"; do
  check_combination
done

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All checks passed on $IP_FAMILY in ${SECONDS}s (${COMBINATIONS[*]})."
else
  echo "Some checks FAILED."
fi
exit "$FAILED"
