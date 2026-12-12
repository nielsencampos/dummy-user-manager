#!/usr/bin/env bash
# Starts a local LanguageTool server for scripts/check_text.py, on 127.0.0.1:8081.
#
# Downloads the official standalone release into .cache/ once (checking its SHA-256), then
# runs it with Java 17 or newer. LanguageTool is LGPL-2.1; it is a development tool only.
#
#   scripts/languagetool.sh               # in the foreground, Ctrl+C stops it
#   scripts/languagetool.sh --background  # returns once the server answers
set -euo pipefail

VERSION=6.6
SHA256=53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631
PORT="${LANGUAGETOOL_PORT:-8081}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/.cache/LanguageTool-$VERSION"

if [[ ! -f "$DIR/languagetool-server.jar" ]]; then
  mkdir -p "$ROOT/.cache"
  zip="$ROOT/.cache/LanguageTool-$VERSION.zip"
  curl -fsSL -o "$zip" "https://languagetool.org/download/LanguageTool-$VERSION.zip"
  echo "$SHA256  $zip" | shasum -a 256 -c --quiet  # shasum: on Linux and macOS alike
  unzip -q "$zip" -d "$ROOT/.cache"
  rm "$zip"
fi

if curl -fsS "http://127.0.0.1:$PORT/v2/languages" > /dev/null 2>&1; then
  echo "Port $PORT already answers: another LanguageTool is running. Use it, stop it, or set" \
    "LANGUAGETOOL_PORT (and LANGUAGETOOL_URL for check_text.py)." >&2
  exit 1
fi

cmd=(java -cp "$DIR/languagetool-server.jar" org.languagetool.server.HTTPServer --port "$PORT")
if [[ "${1:-}" != "--background" ]]; then
  exec "${cmd[@]}"
fi
"${cmd[@]}" > "$ROOT/.cache/languagetool.log" 2>&1 &
pid=$!
for _ in $(seq 1 60); do
  # Our own server must still be running, or something else took the port meanwhile.
  if ! kill -0 "$pid" 2> /dev/null; then
    echo "LanguageTool exited; see .cache/languagetool.log (port $PORT in use? set LANGUAGETOOL_PORT)" >&2
    exit 1
  fi
  if curl -fsS "http://127.0.0.1:$PORT/v2/languages" > /dev/null 2>&1; then
    echo "LanguageTool $VERSION on http://127.0.0.1:$PORT"
    exit 0
  fi
  sleep 1
done
echo "LanguageTool did not start; see .cache/languagetool.log" >&2
exit 1
