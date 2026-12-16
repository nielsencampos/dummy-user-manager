#!/usr/bin/env bash
# Moves a Docker Compose install from PostgreSQL to MySQL, or back, with all its data. The API has to
# be running. It checks everything first, asks once, and only then stops the API.
#
# Usage:
#   scripts/switch_database.sh local                    to the other database, in a container here
#   scripts/switch_database.sh external                 to one that runs somewhere else; asks its URL
#   scripts/switch_database.sh external --url-file F    the same, with the URL in the first line of F
#
# If anything fails, or you press Ctrl-C, .env goes back to what it was and the API starts on the old
# database, which is only read. The old database is never deleted. No password is shown, nor put in an
# argument of a command. If .env has no password for the new local database, one is made and stays there.
#
# Exit codes: 0 when the API runs on the new database; 1 when nothing changed, or everything went back.
set -euo pipefail

cd "$(dirname "$0")/.."

readonly NEW=.env.switch            # .env as it will be
readonly BACKUP=.env.before-switch  # .env as it was, only while the API is down
readonly LOCK=.env.switch.pid       # a link whose target is the process that is running this
readonly COPY_ROWS_PER_SECOND=10000 # half of what was measured on a laptop

# What is exported in this shell would win over .env.
unset DUM_API DUM_DATABASE DATABASE_URL SOURCE_DATABASE_URL POSTGRES_PASSWORD MYSQL_PASSWORD
unset PGSSLMODE PGSSLROOTCERT MYSQL_SSL_CA
export COMPOSE_IGNORE_ORPHANS=true # the other database's container, which the new .env does not know

phase=checking # then: saving (the copy of .env), stopped (the API is down), switched (.env too), done
started=""     # the new database's service, when this script started it

say() { printf '%s\n' "$*" || true; }
fail() {
  say "  ✗ $*" >&2
  exit 1
}

# Docker Compose with the .env given first.
compose() {
  local env_file=$1
  shift
  docker compose --progress quiet --env-file "$env_file" -f docker/docker-compose.yml "$@"
}

# The running container of a service of this install, if any.
container() {
  docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"
}

stop_container() {
  local id
  id=$(container "$1") || true
  if [ -n "$id" ]; then docker stop "$id" >/dev/null 2>&1 || true; fi
}

# Runs a command and shows what it said only if it fails, without a line for each second it waited.
quiet() {
  local output
  if ! output=$("$@" 2>&1 </dev/null); then
    say "$output" | grep -v "Database not ready yet" >&2 || true
    return 1
  fi
}

# Replaces a variable of an env file with a whole line, or adds it; with no line, removes it. The line
# goes through the environment: in an argument, other users of the machine could see the password.
set_line() {
  local file=$1 name=$2 content
  content=$(LINE=${3-} awk -v name="$name" '
    $0 ~ "^[ \t]*(export[ \t]+)?" name "[ \t]*=" { if (!done && ENVIRON["LINE"] != "") print ENVIRON["LINE"]; done = 1; next }
    { print }
    END { if (!done && ENVIRON["LINE"] != "") print ENVIRON["LINE"] }' "$file")
  printf '%s\n' "$content" >"$file"
}

# Waits until the API can use its database. Asked from inside the network, so it needs nothing here.
wait_ready() {
  quiet compose "$1" run --rm -T --no-deps migrate python -c '
import sys, time, urllib.request
end = time.monotonic() + float(sys.argv[1])
while True:
    try:
        urllib.request.urlopen("http://api:8000/health/ready", timeout=3)
        break
    except OSError:
        if time.monotonic() > end:
            sys.exit("The API did not get ready in time.")
        time.sleep(1)
' "$2"
}

# From the old database to the new one. `-e` with no value takes it from this script's environment.
migrate_db() {
  local env_file=$1
  shift
  SOURCE_DATABASE_URL=$old_url compose "$env_file" run --rm -T --no-deps -e SOURCE_DATABASE_URL migrate migrate-db "$@" </dev/null
}

go_back() {
  say "  → Going back to the old database..." >&2
  mv -f "$BACKUP" .env
  rm -f "$NEW"

  if quiet compose .env up -d api && wait_ready .env 90; then
    say "  ✓ The API is up again on the old database, and .env is what it was." >&2
  else
    say "  ✗ .env is what it was, but the API did not start. See why, and start it with:" >&2
    say "      docker compose --env-file .env -f docker/docker-compose.yml up -d" >&2
  fi
}

finish() {
  phase=done
  rm -f "$BACKUP"
  say "  ✓ The API is running on $new_title."

  if [ -n "$old_service" ]; then
    stop_container "$old_service"
    say "  → The old database is stopped, with its data as it was, in the Docker volume $old_place." \
      "Its password is still in .env. Delete them when you are sure that you will not go back."
  else
    say "  → The old database is as it was, on $old_place."
  fi
}

# On any end of the script: an error, Ctrl-C, a closed terminal, or the normal one.
at_exit() {
  local status=$?
  trap - EXIT
  trap '' INT TERM HUP PIPE
  set +e

  # The new .env did not take its place: the old one is still there.
  if [ "$phase" = switched ] && cmp -s .env "$BACKUP"; then
    phase=stopped
  fi

  if [ "$phase" = switched ]; then
    # Did anybody write to the new database already? Then going back would lose it, and the API was
    # working there: it stays.
    quiet compose .env stop -t 30 api

    if ! migrate_db .env --check >/dev/null 2>&1 && quiet compose .env up -d --no-deps api && wait_ready .env 60; then
      say "  ! Something went wrong at the end, but the new database already has changes of its own, so the install stays on it." >&2
      finish
      rm -f "$LOCK"
      exit 0
    fi
  fi

  case "$phase" in
  stopped | switched)
    go_back
    status=1
    say "  → The new database may have a copy of the data, and then another try is refused. $empty_it" >&2
    ;;
  saving) rm -f "$BACKUP" ;;
  done)
    rm -f "$BACKUP"
    status=0 # the move itself is complete, whatever came after it
    ;;
  esac

  rm -f "$NEW"

  if [ "$phase" != done ] && [ -n "$started" ]; then
    stop_container "$started"
  fi

  rm -f "$LOCK"
  exit "$status"
}

# ─── What was asked ──────────────────────────────────────────────────────────

target=${1-}
url_file=""

case "$target:$#:${2-}" in
local:1:) ;;
external:1:) ;;
external:3:--url-file) url_file=$3 ;;
*) fail "Usage: scripts/switch_database.sh local | external [--url-file FILE]" ;;
esac

if [ ! -f .env ] || [ -L .env ]; then
  fail "There must be a .env file in $PWD, and not a link to one."
fi

# One run at a time: two would use the same files, and each could stop the database of the other. Making a
# link either works or finds one already there. After a reboot its process is gone, and the link is taken over.
if ! ln -s "$$" "$LOCK" 2>/dev/null; then
  other=$(readlink "$LOCK" || true)

  if [ -n "$other" ] && ps -p "$other" >/dev/null 2>&1; then
    fail "Another run is in progress: process $other. End it first. If that is something else, delete $LOCK."
  fi

  rm -f "$LOCK"
  ln -s "$$" "$LOCK" || fail "Cannot write in $PWD."
fi

trap at_exit EXIT
trap 'exit 1' INT TERM HUP

if [ -e "$BACKUP" ]; then
  fail "$BACKUP is here: a run was cut by a reboot. If the API is already
    working on the new database, delete that file. If not, go back with:
      rm -f $NEW && mv $BACKUP .env && docker compose --env-file .env -f docker/docker-compose.yml up -d"
fi

# ─── Checks, with the API up ─────────────────────────────────────────────────

umask 077

api=$(compose .env ps -q api | head -n 1)
[ -n "$api" ] || fail "The API is not running. Start it on the old database first."

project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$api")
old_url=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$api" | sed -n 's/^DATABASE_URL=//p')

case "$old_url" in
mysql://*) new_engine=postgresql new_title=PostgreSQL new_service=postgres new_password=POSTGRES_PASSWORD new_volume=pgdata new_port=5432 old_service=mysql old_volume=mysqldata ;;
postgres*://*) new_engine=mysql new_title=MySQL new_service=mysql new_password=MYSQL_PASSWORD new_volume=mysqldata new_port=3306 old_service=postgres old_volume=pgdata ;;
*) fail "Could not find the database of the running API." ;;
esac

# The server, without the user and the password. A local one is named by its volume.
old_place=${old_url##*@}
old_place=${old_place%%\?*}

if [ "${old_place%%:*}" = "$old_service" ]; then
  old_place=${project}_$old_volume
else
  old_service=""
fi

say "Moving to $new_title ($target). The API stays up during the checks."

SOURCE_DATABASE_URL=$old_url compose .env run --rm -T --no-deps -e SOURCE_DATABASE_URL migrate \
  python -c 'import os; raise SystemExit(os.environ["DATABASE_URL"] != os.environ["SOURCE_DATABASE_URL"])' </dev/null >/dev/null 2>&1 ||
  fail "The running API does not use the database that is in .env. Run compose up with this .env first."
wait_ready .env 5 || fail "The API is not working on the old database. Fix that first."

# ─── The new .env, next to the real one ──────────────────────────────────────

cp -p .env "$NEW"
empty_it="Empty it first."
check_it="Check the URL and, if its certificate is checked, MYSQL_SSL_CA or PGSSLROOTCERT in .env."

if [ "$target" = local ]; then
  empty_it="Delete it first, if you do not need what it has:
      docker rm -f \$(docker ps -aq --filter volume=${project}_$new_volume) && docker volume rm ${project}_$new_volume"
  check_it="If its volume is from before, $new_password in .env must be the password it was made with. If its
    first start was interrupted, the volume is incomplete and never works. $empty_it"

  # As Compose reads it: there may be spaces around the =, and a # after them starts a comment.
  if ! grep -Eq "^[[:space:]]*(export[[:space:]]+)?$new_password[[:blank:]]*=([^[:space:]]|[[:blank:]]+[^[:space:]#])" "$NEW"; then
    set_line "$NEW" "$new_password" "$new_password=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
    # Now, and not at the end: the database keeps its first password, also for another try.
    mv -f "$NEW" .env
    cp -p .env "$NEW"
    say "  ✓ Made a password for it: $new_password, in .env."
  fi

  set_line "$NEW" DUM_DATABASE "DUM_DATABASE=$new_engine"
  # As in .env.example: for what runs outside of Docker. At the end, since it uses the password, which
  # has to come before it.
  set_line "$NEW" DATABASE_URL
  set_line "$NEW" DATABASE_URL "DATABASE_URL=$new_engine://dum:\${$new_password}@127.0.0.1:$new_port/dummy_user_manager"
else
  if [ -n "$url_file" ]; then
    [ -r "$url_file" ] || fail "Cannot read $url_file."
    IFS= read -r new_url <"$url_file" || [ -n "$new_url" ] || fail "$url_file is empty."
  else
    printf 'URL of the new database (it is not shown): '
    IFS= read -rs new_url || true
    say
  fi

  case "$new_url" in
  *[\'[:space:]]*) fail "The URL has a space or a quote: URL-encode the special characters of the password." ;;
  mysql://*) url_engine=mysql ;;
  postgresql://* | postgres://*) url_engine=postgresql ;;
  *) fail "The URL must start with $new_engine://." ;;
  esac

  [ "$url_engine" = "$new_engine" ] ||
    fail "The API is already on that kind of database. For two of the same, use pg_dump or mysqldump."

  set_line "$NEW" DUM_DATABASE "DUM_DATABASE=external"
  set_line "$NEW" DATABASE_URL "DATABASE_URL='$new_url'" # in single quotes a $ is only a $
fi

set_line "$NEW" SOURCE_DATABASE_URL # of a move made by hand: it has an old password
original=$(cat .env)

# ─── The new database, still with the API up ─────────────────────────────────

if [ "$target" = local ]; then
  running=$(container "$new_service")
  [ -n "$running" ] || started=$new_service

  say "  → Starting $new_title..."
  quiet compose "$NEW" up -d --wait "$new_service" || fail "$new_title did not start. Nothing changed. $check_it"
fi

quiet compose "$NEW" run --rm -T --no-deps migrate ||
  fail "Could not create the tables in the new database. Nothing changed. $check_it"

rows=$(migrate_db "$NEW" --check) ||
  fail "The data cannot be copied, and nothing changed. If the new database has rows of its own: $empty_it"
say "$rows"
total=$(($(say "$rows" | sed -n 's/^.*: \([0-9][0-9]*\) .*$/\1/p' | paste -sd+ -)))
seconds=$((30 + total / COPY_ROWS_PER_SECOND))

# ─── The question ────────────────────────────────────────────────────────────

say ""
say "Next: stop the API, copy the data, point .env to the new database and start the API on it."
say "  - The API will be down for about $seconds seconds."
say "  - Stop anything else that writes to the old database, such as another API or a script."
say "  - The old database is only read, and it is not deleted."

if [ -z "$old_service" ]; then
  say "  - Its URL leaves .env: keep a copy of it, if you have no other."
fi

printf 'Go on? [y/N] '
IFS= read -r answer || true
say ""

case "$answer" in
y | Y | yes) ;;
*)
  say "Nothing changed. The API is still on the old database."
  exit 1
  ;;
esac

[ "$(cat .env)" = "$original" ] || fail ".env changed meanwhile. Nothing was done: run this again."

# ─── The move: from here on, any failure goes back ───────────────────────────

phase=saving
cp -p .env "$BACKUP"
phase=stopped
quiet compose .env stop -t 30 api || fail "Could not stop the API."
say "  ✓ The API is stopped."

migrate_db "$NEW" >/dev/null || fail "The copy failed."
say "  ✓ The data is copied and compared."

# Before the file: if it were after, a Ctrl-C between the two would not look at the new database.
phase=switched
mv -f "$NEW" .env
quiet compose .env up -d --no-deps api || fail "The API did not start on the new database."
wait_ready .env 90 || fail "The API does not work on the new database."

finish
