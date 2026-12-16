#!/usr/bin/env bash
# The tests of the Go API on PostgreSQL and on MySQL, with the race detector and the coverage. CI runs this
# same script. It needs uv (the schema comes from the Python migrations) and Docker, unless
# TEST_DATABASE_URL and TEST_MYSQL_DATABASE_URL point to servers; the TLS tests always start their own.
#
# Usage: scripts/go_test.sh [arguments of go test, such as -run TestContract]
#   TEST_ENGINE=mysql scripts/go_test.sh   only one database, with no check of the coverage
set -euo pipefail

# Of statements: Go's coverage does not count branches. Raise it when the coverage grows.
readonly MINIMUM=95

cd "$(dirname "$0")/../go"

# dbtest is only for the tests.
packages=$(go list ./... | grep -v /internal/dbtest | paste -sd,)

# -count=1: the cases of the contract and the migrations are outside the Go module, so Go does not see that they
# changed and would show an old result.
go test -count=1 -race -coverpkg="$packages" -coverprofile=coverage.out "$@" ./...

total=$(go tool cover -func=coverage.out | awk '/^total:/ { sub("%", "", $3); print $3 }')
go tool cover -func=coverage.out | awk '$3 != "100.0%"'

if [ "$#" -eq 0 ] && [ -z "${TEST_ENGINE:-}" ] && awk "BEGIN { exit !($total < $MINIMUM) }"; then
  echo "Coverage is ${total}%, below ${MINIMUM}%." >&2
  exit 1
fi
