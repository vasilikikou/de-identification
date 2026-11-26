#!/bin/bash

set -euo pipefail

cd "$(dirname "$0")"

echo
echo "Greek Medical Report Anonymizer"
echo

APP_PORT="8501"

# Sets PY_CMD and ENV_LABEL, or exits with instructions.
source scripts/find_python.sh

# ---------------------------------------------------------------------------
# Dependencies and launch
# ---------------------------------------------------------------------------

# streamlit is the last thing installed, so its absence means the install has
# not run. torch is checked too: it can be missing while streamlit imports fine.
if ! "$PY_CMD" -c "import streamlit, torch, transformers" >/dev/null 2>&1; then
  echo "Installing required packages. The first time this can take several minutes..."
  "$PY_CMD" -m pip install --upgrade pip || fail "Could not upgrade pip."
  "$PY_CMD" -m pip install -e ".[ml,ui]" || fail "Could not install the required packages."

  if ! "$PY_CMD" -c "import streamlit, torch, transformers" >/dev/null 2>&1; then
    echo
    echo "Packages are installed, but one of them will not load. Details:"
    "$PY_CMD" -c "import streamlit, torch, transformers" || true
    fail "The app cannot start until the error above is resolved."
  fi
fi

# Streamlit shows a one-time "enter your email" prompt on a fresh install and
# waits for input, which stalls the launch. Pre-creating the credentials file
# with an empty email skips it. Never overwrite an existing one.
STREAMLIT_CRED="${HOME}/.streamlit/credentials.toml"
if [ ! -f "$STREAMLIT_CRED" ]; then
  mkdir -p "${HOME}/.streamlit"
  printf '[general]\nemail = ""\n' > "$STREAMLIT_CRED"
fi

APP_URL="http://localhost:${APP_PORT}"

echo "Launching web app..."
echo "The browser will open at ${APP_URL} once the app is ready."
echo "Close this window or press Ctrl+C to stop the app."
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
"$PY_CMD" -m streamlit run src/greek_med_anonymizer/web_app.py \
  --server.port="$APP_PORT" \
  --server.headless=true \
  --browser.gatherUsageStats=false
STATUS=$?
set -e

if [ "$STATUS" -ne 0 ] && [ "$STATUS" -ne 130 ]; then
  fail "The web app stopped with an error (exit code ${STATUS}). See the messages above."
fi
