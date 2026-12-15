#!/usr/bin/env bash
# Tests the NetworkPolicies of the Helm chart (charts/dummy-user-manager: the API's and, in local
# mode, PostgreSQL's) on a throwaway kind cluster made by infra/local/ (Terraform), in both database
# modes, one after the other on the same cluster.
#
# Builds the image, creates the cluster, and starts two PostgreSQL containers outside it, on kind's
# Docker network: the "external" database and another one that nothing may reach. Then, for each
# mode, installs the chart (infra/local/app) and checks what the policies allow and what they
# block, printing PASS or FAIL for each:
#
#   ingress     from a pod in another namespace: /health and /health/ready on port 8000 answer,
#               another port on the API pod does not;
#   egress      from the API pod: DNS resolves, the database answers on 5432 and HTTPS reaches
#               api.pwnedpasswords.com; TCP 80 to the internet, the cloud metadata address, other
#               pods in the cluster and the other database outside the cluster are blocked;
#   postgres    (local) only the API pods reach it: a pod in the same namespace and one in another
#               namespace are blocked on 5432; from the PostgreSQL pod, DNS and the internet are
#               blocked;
#   external    (external) the chart rendered no PostgreSQL object, the API reaches the external
#               database's address and no other 5432;
#   end to end  the test admin logs in, and creating a user with a breached password gives 422 and
#               with a strong random one gives 201 (the breached password check goes through the
#               policy, and the user is written to that mode's database);
#   control     the NetworkPolicies are deleted and the blocked traffic now goes through, so it is
#               the policies that block it, not something else.
#
# The cluster, the Terraform state, the containers and the image are always removed at the end,
# also on failure or Ctrl+C. Exits non-zero when any check fails.
#
# Needs docker, kind, kubectl and terraform. Usage: scripts/k8s_netpol_check.sh [local|external]
# (both by default).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_DIR="$ROOT/infra/local/cluster"
APP_DIR="$ROOT/infra/local/app"

CLUSTER_NAME="${CLUSTER_NAME:-dum-netpol-check}"
IMAGE="dummy-user-manager:netpol-check"
WORKSPACE="netpol-check"   # own Terraform workspace: never touches a state you made by hand
NS="dummy-user-manager"
PROBE_NS="netpol-probe"
RELEASE="dummy-user-manager"
API_SELECTOR="app.kubernetes.io/instance=$RELEASE,app.kubernetes.io/component=api"
PG_POD="$RELEASE-postgres-0"
PG_HOST="$RELEASE-postgres"
# Outside the cluster, on kind's Docker network: the external database, and another PostgreSQL
# that the API must not reach in either mode.
EXT_DB="dum-netpol-external-db"
OTHER_DB="dum-netpol-other-db"
if [ "$#" -eq 0 ]; then
  MODES=(local external)
else
  MODES=("$@")
fi
PUBLIC_IP="1.1.1.1"         # a public address for the PostgreSQL pod's egress check (TCP 443)
EXTRA_PORT=8081            # a second listener on the API pod, which ingress must not reach

WORK="$(mktemp -d)"
KUBECONFIG_PATH="$WORK/kubeconfig"
FAILED=0

log() { printf '\n==> %s\n' "$*"; }
k() { kubectl --kubeconfig "$KUBECONFIG_PATH" "$@"; }
tf() { terraform -chdir="$1" "${@:2}"; }

for tool in docker kind kubectl terraform; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 2; }
done
for mode in "${MODES[@]}"; do
  case "$mode" in
    local | external) ;;
    *) echo "Unknown mode: $mode (local or external)" >&2; exit 2 ;;
  esac
done

cluster_vars=(
  -var "cluster_name=$CLUSTER_NAME"
  -var "kubeconfig_path=$KUBECONFIG_PATH"
  -var "image=$IMAGE"
)
app_vars=(
  -var "kubeconfig_path=$KUBECONFIG_PATH"
  -var "context=kind-$CLUSTER_NAME"
  -var "image=$IMAGE"
  -var "release_name=$RELEASE"
  -var "namespace=$NS"
)

cleanup() {
  local status=$?
  set +e
  log "Cleaning up"
  # Deleting the cluster removes everything in it; the app state is dropped with its workspace.
  if [ -d "$CLUSTER_DIR/.terraform" ]; then
    tf "$CLUSTER_DIR" workspace select "$WORKSPACE" >/dev/null 2>&1 &&
      tf "$CLUSTER_DIR" destroy -auto-approve -input=false "${cluster_vars[@]}" -var "image_id=" >/dev/null
  fi
  kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME" && kind delete cluster --name "$CLUSTER_NAME"
  for dir in "$CLUSTER_DIR" "$APP_DIR"; do
    if [ -d "$dir/.terraform" ]; then
      tf "$dir" workspace select default >/dev/null 2>&1
      tf "$dir" workspace delete -force "$WORKSPACE" >/dev/null 2>&1
    fi
  done
  docker rm -f "$EXT_DB" "$OTHER_DB" >/dev/null 2>&1
  docker image rm "$IMAGE" >/dev/null 2>&1
  rm -rf "$WORK"
  echo "Removed the cluster $CLUSTER_NAME, the Terraform workspace $WORKSPACE, the containers" \
    "$EXT_DB and $OTHER_DB and the image $IMAGE."
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Runs inside the pods (the API image, so no extra image is pulled); stdlib only.
#   exit 0: reached (prints the address, "connected" or the HTTP status)
#   exit 3: blocked (refused, timed out, unreachable)
#   other:  the check itself broke, never counted as "blocked"
# shellcheck disable=SC2016
PROBE_PY='
import socket, sys, urllib.error, urllib.request
mode, *args = sys.argv[1:]
try:
    if mode == "dns":
        info = socket.getaddrinfo(args[0], 443, proto=socket.IPPROTO_TCP)
        print(", ".join(sorted({i[4][0] for i in info})))
    elif mode == "tcp":
        socket.create_connection((args[0], int(args[1])), timeout=4).close()
        print("connected")
    elif mode == "http":
        with urllib.request.urlopen(args[0], timeout=8) as response:
            print(response.status)
    else:
        sys.exit(f"unknown mode {mode}")
except urllib.error.HTTPError as error:
    print(error.code)
except OSError as error:
    print(f"blocked ({type(error).__name__}: {error})")
    sys.exit(3)
'

# Logs in as the test admin and creates a user; credentials come on stdin, never in argv.
# Prints the HTTP status of the creation (or of the login, when it fails).
# shellcheck disable=SC2016
E2E_PY='
import json, secrets, string, sys, urllib.error, urllib.parse, urllib.request
base, kind = sys.argv[1], sys.argv[2]
email, password = sys.stdin.read().split("\n")[:2]

def call(request):
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None

form = urllib.parse.urlencode({"username": email, "password": password}).encode()
status, body = call(urllib.request.Request(f"{base}/auth/token", data=form))
if kind == "login" or status != 200:
    print(status)
    sys.exit(0)
if kind == "breached":
    new_password = "Password1!"
else:
    alphabet = string.ascii_letters + string.digits
    new_password = "Aa1!" + "".join(secrets.choice(alphabet) for _ in range(20))
user = {
    "name": "Netpol Check",
    "email": f"netpol-{secrets.token_hex(4)}@example.com",
    "password": new_password,
}
request = urllib.request.Request(
    f"{base}/users",
    data=json.dumps(user).encode(),
    headers={"Authorization": f"Bearer {body["access_token"]}", "Content-Type": "application/json"},
)
print(call(request)[0])
'

# check NAME EXPECT(reach|block|<http status>) NS POD -- probe args...
check() {
  local name=$1 expect=$2 ns=$3 pod=$4
  shift 5
  local out code=0
  out=$(k -n "$ns" exec "$pod" -- python -c "$PROBE_PY" "$@" 2>"$WORK/stderr") || code=$?
  report "$name" "$expect" "$code" "$out"
}

report() {
  local name=$1 expect=$2 code=$3 out=$4 ok=false
  out=$(printf '%s' "$out" | tail -n 1)
  # Exit 0 and 3 are answers; anything else is the check breaking: show why.
  if [ "$code" -ne 0 ] && [ "$code" -ne 3 ]; then
    out="error (exit $code): $(tail -n 3 "$WORK/stderr" | tr '\n' ' ')"
  fi
  case "$expect" in
    reach) [ "$code" -eq 0 ] && ok=true ;;
    block) [ "$code" -eq 3 ] && ok=true ;;
    *) [ "$code" -eq 0 ] && [ "$out" = "$expect" ] && ok=true ;;
  esac
  if $ok; then
    printf 'PASS  %-62s %s\n' "$name" "$out"
  else
    printf 'FAIL  %-62s expected %s, got: %s\n' "$name" "$expect" "$out"
    FAILED=1
  fi
}

# The PostgreSQL image has no Python: busybox nc and nslookup, with the same exit codes as PROBE_PY.
# shellcheck disable=SC2016
PG_PROBE_SH='
case "$0" in
  tcp) nc -w 4 "$1" "$2" </dev/null >/dev/null 2>&1 && echo connected || { echo blocked; exit 3; } ;;
  dns) nslookup "$1" >/dev/null 2>&1 && echo resolved || { echo "blocked (no DNS)"; exit 3; } ;;
  *) echo "unknown mode $0"; exit 2 ;;
esac
'

# pg_check NAME EXPECT(reach|block) -- probe args... (run inside the PostgreSQL pod)
pg_check() {
  local name=$1 expect=$2 out code=0
  shift 3
  out=$(k -n "$NS" exec "$PG_POD" -c postgres -- sh -c "$PG_PROBE_SH" "$@" 2>"$WORK/stderr") ||
    code=$?
  report "$name" "$expect" "$code" "$out"
}

e2e() {
  local name=$1 expect=$2 kind=$3 out code=0
  out=$(printf '%s\n%s\n' "$ADMIN_EMAIL" "$ADMIN_PASSWORD" |
    k -n "$PROBE_NS" exec -i probe -- python -c "$E2E_PY" "$API_URL" "$kind" 2>"$WORK/stderr") ||
    code=$?
  report "$name" "$expect" "$code" "$out"
}

# report_bool NAME OK(true|false) DETAIL: for a check that is not a probe.
report_bool() {
  if $2; then
    printf 'PASS  %-62s %s\n' "$1" "$3"
  else
    printf 'FAIL  %-62s %s\n' "$1" "$3"
    FAILED=1
  fi
}

# The PostgreSQL image the chart pins (repository, tag and digest in its values).
postgres_image() {
  awk '
    /^postgresql:/ { in_pg = 1 }
    in_pg && /^[^ #]/ && !/^postgresql:/ { in_pg = 0 }
    in_pg && $1 == "repository:" { repo = $2 }
    in_pg && $1 == "tag:" { tag = $2 }
    in_pg && $1 == "digest:" { digest = $2; exit }
    END { printf "%s:%s@%s", repo, tag, digest }
  ' "$ROOT/charts/dummy-user-manager/values.yaml"
}

log "Building $IMAGE"
docker build -f "$ROOT/docker/Dockerfile" -t "$IMAGE" "$ROOT"
IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"

log "Creating the kind cluster $CLUSTER_NAME (infra/local/cluster)"
tf "$CLUSTER_DIR" init -input=false >/dev/null
tf "$CLUSTER_DIR" workspace select -or-create "$WORKSPACE" >/dev/null
tf "$CLUSTER_DIR" apply -auto-approve -input=false "${cluster_vars[@]}" -var "image_id=$IMAGE_ID"

log "Starting $EXT_DB and $OTHER_DB on kind's Docker network (outside the cluster)"
PG_IMAGE="$(postgres_image)"
EXT_DB_PASSWORD="$(od -An -tx1 -N24 /dev/urandom | tr -d ' \n')"  # hex: letters and digits
for name in "$EXT_DB" "$OTHER_DB"; do
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" --network kind \
    -e POSTGRES_USER=dum -e POSTGRES_DB=dummy_user_manager -e POSTGRES_PASSWORD="$EXT_DB_PASSWORD" \
    "$PG_IMAGE" >/dev/null
done
for name in "$EXT_DB" "$OTHER_DB"; do
  for _ in $(seq 60); do
    docker exec "$name" pg_isready -U dum -d dummy_user_manager -h 127.0.0.1 >/dev/null 2>&1 && break
    sleep 1
  done
done
EXT_DB_IP="$(docker inspect -f '{{(index .NetworkSettings.Networks "kind").IPAddress}}' "$EXT_DB")"
OTHER_DB_IP="$(docker inspect -f '{{(index .NetworkSettings.Networks "kind").IPAddress}}' "$OTHER_DB")"
echo "$EXT_DB at $EXT_DB_IP, $OTHER_DB at $OTHER_DB_IP"

tf "$APP_DIR" init -input=false >/dev/null
tf "$APP_DIR" workspace select -or-create "$WORKSPACE" >/dev/null

log "Starting the probe pod in the namespace $PROBE_NS"
# A pod with no NetworkPolicy, outside the API's namespace. It runs as root to listen on 443 too:
# the policy allows egress to 443, but only to public addresses.
k create namespace "$PROBE_NS"
k -n "$PROBE_NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: probe
spec:
  automountServiceAccountToken: false
  securityContext:
    runAsUser: 0
  containers:
    - name: probe
      image: $IMAGE
      imagePullPolicy: Never
      command: ["sh", "-c", "python -m http.server 8080 -d /tmp & python -m http.server 443 -d /tmp & wait"]
EOF
k -n "$PROBE_NS" wait --for=condition=Ready pod/probe --timeout=120s
PROBE_IP="$(k -n "$PROBE_NS" get pod probe -o jsonpath='{.status.podIP}')"
KUBE_API_IP="$(k -n default get service kubernetes -o jsonpath='{.spec.clusterIP}')"
API_URL="http://$RELEASE.$NS.svc.cluster.local"
check "probe pod listens on 8080 and 443 (sanity)" reach "$PROBE_NS" probe -- tcp 127.0.0.1 443

# app_vars_for MODE: the app stack's variables for a database mode.
app_vars_for() {
  if [ "$1" = external ]; then
    printf '%s\n' -var "database_mode=external" \
      -var "external_database_url=postgresql://dum:$EXT_DB_PASSWORD@$EXT_DB_IP:5432/dummy_user_manager" \
      -var "external_database_cidrs=[\"$EXT_DB_IP/32\"]"
  else
    printf '%s\n' -var "database_mode=local"
  fi
}

# deploy MODE: installs the chart through infra/local/app, then the probe pod in the API's namespace.
deploy() {
  local mode=$1 mode_vars
  mapfile -t mode_vars < <(app_vars_for "$mode")
  log "[$mode] Installing the chart (infra/local/app, database_mode=$mode)"
  tf "$APP_DIR" apply -auto-approve -input=false "${app_vars[@]}" "${mode_vars[@]}"
  ADMIN_EMAIL="$(tf "$APP_DIR" output -raw admin_email)"
  ADMIN_PASSWORD="$(tf "$APP_DIR" output -raw admin_password)"

  if [ "$mode" = local ]; then
    k -n "$NS" rollout status "statefulset/$PG_HOST" --timeout=180s
  fi
  k -n "$NS" rollout status "deployment/$RELEASE" --timeout=180s
  k -n "$NS" get networkpolicy,pdb,statefulset,pods,svc -o wide

  # A pod in the API's own namespace, without the API's labels: the same namespace is not enough to
  # reach PostgreSQL. It follows the namespace's Pod Security "restricted" profile.
  k -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: probe
  labels:
    app: netpol-probe
spec:
  automountServiceAccountToken: false
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: probe
      image: $IMAGE
      imagePullPolicy: Never
      command: ["python", "-c", "import time; time.sleep(86400)"]
      securityContext:
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
EOF
  k -n "$NS" wait --for=condition=Ready pod/probe --timeout=120s

  API_POD="$(k -n "$NS" get pod -l "$API_SELECTOR" -o jsonpath='{.items[0].metadata.name}')"
  API_IP="$(k -n "$NS" get pod "$API_POD" -o jsonpath='{.status.podIP}')"

  # A second listener on the API pod: ingress to it must be blocked, and the control shows it is up.
  k -n "$NS" exec "$API_POD" -- sh -c \
    "nohup python -m http.server $EXTRA_PORT -d /tmp >/dev/null 2>&1 &"
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    k -n "$NS" exec "$API_POD" -- python -c "$PROBE_PY" tcp 127.0.0.1 "$EXTRA_PORT" >/dev/null 2>&1 &&
      break
    sleep 1
  done
}

# undeploy MODE: uninstalls the chart and deletes the namespace (the state stays in the workspace).
undeploy() {
  local mode=$1 mode_vars
  mapfile -t mode_vars < <(app_vars_for "$mode")
  log "[$mode] Uninstalling the chart and deleting the namespace $NS"
  tf "$APP_DIR" destroy -auto-approve -input=false "${app_vars[@]}" "${mode_vars[@]}" >/dev/null
}

blocked_checks() {
  local mode=$1 expect=$2
  check "[$mode] ingress: other namespace -> API pod :$EXTRA_PORT" "$expect" "$PROBE_NS" probe -- \
    tcp "$API_IP" "$EXTRA_PORT"
  check "[$mode] egress: API pod -> api.pwnedpasswords.com:80" "$expect" "$NS" "$API_POD" -- \
    tcp api.pwnedpasswords.com 80
  check "[$mode] egress: API pod -> pod in another namespace :8080" "$expect" "$NS" "$API_POD" -- \
    tcp "$PROBE_IP" 8080
  check "[$mode] egress: API pod -> pod in another namespace :443" "$expect" "$NS" "$API_POD" -- \
    tcp "$PROBE_IP" 443
  check "[$mode] egress: API pod -> Kubernetes API $KUBE_API_IP:443" "$expect" "$NS" "$API_POD" -- \
    tcp "$KUBE_API_IP" 443
  check "[$mode] egress: API pod -> other database $OTHER_DB_IP:5432" "$expect" "$NS" "$API_POD" -- \
    tcp "$OTHER_DB_IP" 5432
  if [ "$mode" = local ]; then
    check "[$mode] postgres: other namespace -> $PG_HOST.$NS:5432" "$expect" "$PROBE_NS" probe -- \
      tcp "$PG_HOST.$NS.svc.cluster.local" 5432
    check "[$mode] postgres: non-API pod, same namespace -> $PG_HOST:5432" "$expect" "$NS" probe -- \
      tcp "$PG_HOST" 5432
    pg_check "[$mode] postgres: PostgreSQL pod DNS (api.pwnedpasswords.com)" "$expect" -- \
      dns api.pwnedpasswords.com
    pg_check "[$mode] postgres: PostgreSQL pod -> $PUBLIC_IP:443 (internet)" "$expect" -- \
      tcp "$PUBLIC_IP" 443
  fi
}

run_mode() {
  local mode=$1 db_host db_name objects pdb
  deploy "$mode"

  log "[$mode] Checks with the NetworkPolicies"
  check "[$mode] ingress: other namespace -> service /health" 200 "$PROBE_NS" probe -- \
    http "$API_URL/health"
  check "[$mode] ingress: other namespace -> API pod :8000/health" 200 "$PROBE_NS" probe -- \
    http "http://$API_IP:8000/health"
  check "[$mode] ingress: other namespace -> service /health/ready (queries the database)" 200 \
    "$PROBE_NS" probe -- http "$API_URL/health/ready"
  check "[$mode] egress: API pod DNS (api.pwnedpasswords.com)" reach "$NS" "$API_POD" -- \
    dns api.pwnedpasswords.com
  if [ "$mode" = local ]; then
    db_host=$PG_HOST db_name="$PG_HOST:5432 (PostgreSQL)"
  else
    db_host=$EXT_DB_IP db_name="external database $EXT_DB_IP:5432"
  fi
  check "[$mode] egress: API pod -> $db_name" reach "$NS" "$API_POD" -- tcp "$db_host" 5432
  check "[$mode] egress: API pod -> https://api.pwnedpasswords.com" 200 "$NS" "$API_POD" -- \
    http https://api.pwnedpasswords.com/range/00000
  check "[$mode] egress: API pod -> 169.254.169.254:80 (cloud metadata)" block "$NS" "$API_POD" -- \
    tcp 169.254.169.254 80
  blocked_checks "$mode" block

  pdb="$(k -n "$NS" get pdb "$RELEASE" -o jsonpath='{.spec.minAvailable}' 2>/dev/null || true)"
  report_bool "[$mode] chart: PodDisruptionBudget minAvailable" \
    "$([ "$pdb" = 1 ] && echo true || echo false)" "${pdb:-none}"
  objects="$(k -n "$NS" get statefulset,pvc,svc -l app.kubernetes.io/component=database -o name)"
  if [ "$mode" = external ]; then
    report_bool "[$mode] chart: no PostgreSQL object rendered" \
      "$([ -z "$objects" ] && echo true || echo false)" "${objects:-none}"
  else
    report_bool "[$mode] chart: PostgreSQL StatefulSet, PVC and Service" \
      "$([ "$(printf '%s\n' "$objects" | grep -c .)" -eq 3 ] && echo true || echo false)" \
      "$(printf '%s' "$objects" | tr '\n' ' ')"
  fi

  e2e "[$mode] end to end: admin login" 200 login
  e2e "[$mode] end to end: create user with Password1! (breached)" 422 breached
  e2e "[$mode] end to end: create user with a strong random password" 201 strong
  if [ "$mode" = external ]; then
    # The users went to the database outside the cluster: the test admin and the one just created.
    local users
    users="$(docker exec "$EXT_DB" psql -U dum -d dummy_user_manager -tAc 'SELECT count(*) FROM users')"
    report_bool "[$mode] end to end: users stored in $EXT_DB" \
      "$([ "$users" -ge 2 ] 2>/dev/null && echo true || echo false)" "$users users"
  fi

  log "[$mode] Negative control: without the NetworkPolicies, the blocked traffic goes through"
  if [ "$mode" = local ]; then
    k -n "$NS" delete networkpolicy "$RELEASE" "$PG_HOST"
  else
    k -n "$NS" delete networkpolicy "$RELEASE"
  fi
  sleep 5
  blocked_checks "$mode" reach
  echo "SKIP  [$mode] egress: API pod -> 169.254.169.254:80 without the policy  no metadata endpoint on a local kind host, so it times out either way"

  undeploy "$mode"
}

for mode in "${MODES[@]}"; do
  run_mode "$mode"
done

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All network checks passed (${MODES[*]})."
else
  echo "Some network checks FAILED."
fi
exit "$FAILED"
