#!/usr/bin/env bash
# Tests the NetworkPolicies of k8s/ (the API's in networkpolicy.yaml, PostgreSQL's in postgres.yaml)
# on a throwaway kind cluster made by infra/local/ (Terraform).
#
# Builds the image, creates the cluster, applies k8s/*.yaml, then checks what the policy allows
# and what it blocks, printing PASS or FAIL for each:
#
#   ingress     from a pod in another namespace: /health on port 8000 answers, another port on the
#               API pod does not;
#   egress      from the API pod: DNS resolves, PostgreSQL answers on 5432 and HTTPS reaches
#               api.pwnedpasswords.com; TCP 80 to the internet, the cloud metadata address and other
#               pods in the cluster are blocked;
#   postgres    only the API pods reach it: a pod in the same namespace and one in another
#               namespace are blocked on 5432; from the PostgreSQL pod, DNS and the internet are
#               blocked;
#   end to end  the test admin logs in, and creating a user with a breached password gives 422 and
#               with a strong random one gives 201 (the breached password check goes through the
#               policy);
#   control     both NetworkPolicies are deleted and the blocked traffic now goes through, so it is
#               the policies that block it, not something else.
#
# The cluster, the Terraform state and the image are always removed at the end, also on failure or
# Ctrl+C. Exits non-zero when any check fails.
#
# Needs docker, kind, kubectl and terraform. Usage: scripts/k8s_netpol_check.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_DIR="$ROOT/infra/local/cluster"
APP_DIR="$ROOT/infra/local/app"

CLUSTER_NAME="${CLUSTER_NAME:-dum-netpol-check}"
IMAGE="dummy-user-manager:netpol-check"
WORKSPACE="netpol-check"   # own Terraform workspace: never touches a state you made by hand
NS="dummy-user-manager"
PROBE_NS="netpol-probe"
PG_POD="dummy-user-manager-postgres-0"
PG_HOST="dummy-user-manager-postgres"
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

cluster_vars=(
  -var "cluster_name=$CLUSTER_NAME"
  -var "kubeconfig_path=$KUBECONFIG_PATH"
  -var "image=$IMAGE"
)
app_vars=(
  -var "kubeconfig_path=$KUBECONFIG_PATH"
  -var "context=kind-$CLUSTER_NAME"
  -var "image=$IMAGE"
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
  docker image rm "$IMAGE" >/dev/null 2>&1
  rm -rf "$WORK"
  echo "Removed the cluster $CLUSTER_NAME, the Terraform workspace $WORKSPACE and the image $IMAGE."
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

log "Building $IMAGE"
docker build -f "$ROOT/docker/Dockerfile" -t "$IMAGE" "$ROOT"
IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"

log "Creating the kind cluster $CLUSTER_NAME (infra/local/cluster)"
tf "$CLUSTER_DIR" init -input=false >/dev/null
tf "$CLUSTER_DIR" workspace select -or-create "$WORKSPACE" >/dev/null
tf "$CLUSTER_DIR" apply -auto-approve -input=false "${cluster_vars[@]}" -var "image_id=$IMAGE_ID"

log "Applying k8s/*.yaml (infra/local/app)"
tf "$APP_DIR" init -input=false >/dev/null
tf "$APP_DIR" workspace select -or-create "$WORKSPACE" >/dev/null
tf "$APP_DIR" apply -auto-approve -input=false "${app_vars[@]}"
ADMIN_EMAIL="$(tf "$APP_DIR" output -raw admin_email)"
ADMIN_PASSWORD="$(tf "$APP_DIR" output -raw admin_password)"

k -n "$NS" rollout status statefulset/dummy-user-manager-postgres --timeout=180s
k -n "$NS" rollout status deployment/dummy-user-manager --timeout=180s
k -n "$NS" get networkpolicy,pods,svc -o wide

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
# And one in the API's own namespace, without the API's label: the same namespace is not enough to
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
k -n "$PROBE_NS" wait --for=condition=Ready pod/probe --timeout=120s
k -n "$NS" wait --for=condition=Ready pod/probe --timeout=120s

API_POD="$(k -n "$NS" get pod -l app=dummy-user-manager -o jsonpath='{.items[0].metadata.name}')"
API_IP="$(k -n "$NS" get pod "$API_POD" -o jsonpath='{.status.podIP}')"
PROBE_IP="$(k -n "$PROBE_NS" get pod probe -o jsonpath='{.status.podIP}')"
KUBE_API_IP="$(k -n default get service kubernetes -o jsonpath='{.spec.clusterIP}')"
API_URL="http://dummy-user-manager.$NS.svc.cluster.local"

# A second listener on the API pod: ingress to it must be blocked, and the control shows it is up.
k -n "$NS" exec "$API_POD" -- sh -c \
  "nohup python -m http.server $EXTRA_PORT -d /tmp >/dev/null 2>&1 &"
for _ in 1 2 3 4 5 6 7 8 9 10; do
  k -n "$NS" exec "$API_POD" -- python -c "$PROBE_PY" tcp 127.0.0.1 "$EXTRA_PORT" >/dev/null 2>&1 &&
    break
  sleep 1
done
# The probe's own listeners answer (checked from inside the probe pod).
check "probe pod listens on 8080 and 443 (sanity)" reach "$PROBE_NS" probe -- tcp 127.0.0.1 443

blocked_checks() {
  local expect=$1
  check "ingress: other namespace -> API pod :$EXTRA_PORT" "$expect" "$PROBE_NS" probe -- \
    tcp "$API_IP" "$EXTRA_PORT"
  check "egress: API pod -> api.pwnedpasswords.com:80" "$expect" "$NS" "$API_POD" -- \
    tcp api.pwnedpasswords.com 80
  check "egress: API pod -> pod in another namespace :8080" "$expect" "$NS" "$API_POD" -- \
    tcp "$PROBE_IP" 8080
  check "egress: API pod -> pod in another namespace :443" "$expect" "$NS" "$API_POD" -- \
    tcp "$PROBE_IP" 443
  check "egress: API pod -> Kubernetes API service $KUBE_API_IP:443" "$expect" "$NS" "$API_POD" -- \
    tcp "$KUBE_API_IP" 443
  check "postgres: other namespace -> $PG_HOST.$NS:5432" "$expect" "$PROBE_NS" probe -- \
    tcp "$PG_HOST.$NS.svc.cluster.local" 5432
  check "postgres: non-API pod, same namespace -> $PG_HOST:5432" "$expect" "$NS" probe -- \
    tcp "$PG_HOST" 5432
  pg_check "postgres: PostgreSQL pod DNS (api.pwnedpasswords.com)" "$expect" -- \
    dns api.pwnedpasswords.com
  pg_check "postgres: PostgreSQL pod -> $PUBLIC_IP:443 (internet)" "$expect" -- \
    tcp "$PUBLIC_IP" 443
}

log "Checks with the NetworkPolicy"
check "ingress: other namespace -> service /health" 200 "$PROBE_NS" probe -- http "$API_URL/health"
check "ingress: other namespace -> API pod :8000/health" 200 "$PROBE_NS" probe -- \
  http "http://$API_IP:8000/health"
check "egress: API pod DNS (api.pwnedpasswords.com)" reach "$NS" "$API_POD" -- \
  dns api.pwnedpasswords.com
check "egress: API pod -> $PG_HOST:5432 (PostgreSQL)" reach "$NS" "$API_POD" -- \
  tcp "$PG_HOST" 5432
check "egress: API pod -> https://api.pwnedpasswords.com" 200 "$NS" "$API_POD" -- \
  http https://api.pwnedpasswords.com/range/00000
check "egress: API pod -> 169.254.169.254:80 (cloud metadata)" block "$NS" "$API_POD" -- \
  tcp 169.254.169.254 80
blocked_checks block
e2e "end to end: admin login" 200 login
e2e "end to end: create user with Password1! (breached)" 422 breached
e2e "end to end: create user with a strong random password" 201 strong

log "Negative control: without the NetworkPolicies, the blocked traffic goes through"
k -n "$NS" delete networkpolicy dummy-user-manager dummy-user-manager-postgres
sleep 5
blocked_checks reach
echo "SKIP  egress: API pod -> 169.254.169.254:80 without the policy        no metadata endpoint on a local kind host, so it times out either way"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All network checks passed."
else
  echo "Some network checks FAILED."
fi
exit "$FAILED"
