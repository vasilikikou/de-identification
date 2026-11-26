#!/bin/bash

set -euo pipefail

cd "$(dirname "$0")"

echo
echo "Greek Medical Report Anonymization Review Tool"
echo

APP_PORT="8000"

# Sets PY_CMD and ENV_LABEL, or exits with instructions.
source scripts/find_python.sh

# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

# fastapi is the marker for the review extra; torch is checked separately
# because it can be missing while the rest imports fine.
if ! "$PY_CMD" -c "import fastapi, uvicorn, torch, transformers" >/dev/null 2>&1; then
  echo "Installing required packages. The first time this can take several minutes..."
  "$PY_CMD" -m pip install --upgrade pip || fail "Could not upgrade pip."
  "$PY_CMD" -m pip install -e ".[ml,ui,review]" || fail "Could not install the required packages."

  if ! "$PY_CMD" -c "import fastapi, uvicorn, torch, transformers" >/dev/null 2>&1; then
    echo
    echo "Packages are installed, but one of them will not load. Details:"
    "$PY_CMD" -c "import fastapi, uvicorn, torch, transformers" || true
    fail "The tool cannot start until the error above is resolved."
  fi
fi

# ---------------------------------------------------------------------------
# Launch
# ---------------------------------------------------------------------------

APP_URL="http://localhost:${APP_PORT}"

echo "Starting the anonymization review tool..."
echo "The browser will open at ${APP_URL} once it is ready."
echo "The model is loaded the first time you press 'Anonymize with AI',"
echo "which takes a few seconds."
echo "Close this window or press Ctrl+C to stop."
echo

# Open the browser once the server actually answers, rather than immediately.
(
  for _ in $(seq 1 90); do
    if curl -s -o /dev/null --max-time 2 "$APP_URL"; then
      open "$APP_URL" >/dev/null 2>&1
      exit 0
    fi
    sleep 1
  done
) &
OPENER_PID=$!

cleanup() {
  kill "$OPENER_PID" >/dev/null 2>&1 || true
}
trap cleanup EXIT

set +e
"$PY_CMD" -m uvicorn review_app.server:app \
  --app-dir . \
  --host 127.0.0.1 \
  --port "$APP_PORT"
STATUS=$?
set -e

if [ "$STATUS" -ne 0 ] && [ "$STATUS" -ne 130 ]; then
  fail "The anonymization review tool stopped with an error (exit code ${STATUS}). See the messages above."
fi
