# Finds a Python interpreter new enough to run this project and sets:
#
#   PY_CMD     the interpreter to use
#   ENV_LABEL  a human-readable description of where it came from
#
# Sourced by the launchers:  source scripts/find_python.sh
# It never runs on its own, and it exits the calling script with a clear
# message if no usable Python can be found or made.
#
# Four stages, each tested for version before it is committed to:
#   1. an already-active conda environment
#   2. an existing .venv in the project folder
#   3. any suitable python3.x on the system -> a fresh .venv
#   4. a dedicated conda environment with a pinned Python

MIN_MAJOR="${MIN_MAJOR:-3}"
MIN_MINOR="${MIN_MINOR:-10}"
CONDA_PY_VERSION="${CONDA_PY_VERSION:-3.11}"
CONDA_ENV_NAME="${CONDA_ENV_NAME:-greek-med-arm}"

PY_CMD=""
ENV_LABEL=""

fail() {
  echo
  echo "$@"
  echo
  read -r -p "Press Enter to close..."
  exit 1
}

# True if the given python binary exists and is new enough.
python_ok() {
  local candidate="$1"
  if [ ! -x "$candidate" ] && ! command -v "$candidate" >/dev/null 2>&1; then
    return 1
  fi
  "$candidate" -c \
    "import sys; raise SystemExit(0 if sys.version_info >= (${MIN_MAJOR}, ${MIN_MINOR}) else 1)" \
    >/dev/null 2>&1
}

python_version_of() {
  "$1" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || echo "unknown"
}


# ---------------------------------------------------------------------------
# Stage 1: an already-active conda environment, if it is new enough
# ---------------------------------------------------------------------------

if [ -z "$PY_CMD" ] && [ -n "${CONDA_PREFIX:-}" ]; then
  if python_ok "${CONDA_PREFIX}/bin/python"; then
    PY_CMD="${CONDA_PREFIX}/bin/python"
    ENV_LABEL="active conda environment (Python $(python_version_of "$PY_CMD"))"
  else
    echo "Active conda environment has Python $(python_version_of "${CONDA_PREFIX}/bin/python"); too old, skipping it."
  fi
fi

# ---------------------------------------------------------------------------
# Stage 2: an existing .venv, if it is new enough (otherwise rebuild it)
# ---------------------------------------------------------------------------

if [ -z "$PY_CMD" ] && [ -x ".venv/bin/python" ]; then
  if python_ok ".venv/bin/python"; then
    PY_CMD=".venv/bin/python"
    ENV_LABEL="local .venv (Python $(python_version_of "$PY_CMD"))"
  else
    echo "Existing .venv has Python $(python_version_of ".venv/bin/python"); too old, removing it."
    rm -rf .venv
  fi
fi

# ---------------------------------------------------------------------------
# Stage 3: any suitable python3.x on the system -> build a fresh .venv
# ---------------------------------------------------------------------------

if [ -z "$PY_CMD" ]; then
  BASE_PY=""
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if python_ok "$candidate"; then
      BASE_PY="$candidate"
      break
    fi
  done

  if [ -n "$BASE_PY" ]; then
    echo "Found $BASE_PY (Python $(python_version_of "$BASE_PY"))."
    echo "Creating local virtual environment..."
    rm -rf .venv
    "$BASE_PY" -m venv .venv || fail "Could not create the virtual environment."
    PY_CMD=".venv/bin/python"
    ENV_LABEL="local .venv (Python $(python_version_of "$PY_CMD"))"
  fi
fi

# ---------------------------------------------------------------------------
# Stage 4: fall back to a dedicated conda environment with a pinned Python
# ---------------------------------------------------------------------------

if [ -z "$PY_CMD" ]; then
  CONDA_BIN=""
  if [ -n "${CONDA_EXE:-}" ] && [ -x "${CONDA_EXE}" ]; then
    CONDA_BIN="${CONDA_EXE}"
  elif command -v conda >/dev/null 2>&1; then
    CONDA_BIN="$(command -v conda)"
  else
    for guess in \
      "$HOME/miniconda3/bin/conda" \
      "$HOME/anaconda3/bin/conda" \
      "$HOME/miniforge3/bin/conda" \
      "$HOME/mambaforge/bin/conda" \
      "$HOME/opt/miniconda3/bin/conda" \
      "$HOME/opt/anaconda3/bin/conda" \
      "/opt/homebrew/Caskroom/miniconda/base/bin/conda" \
      "/opt/miniconda3/bin/conda" \
      "/opt/anaconda3/bin/conda"
    do
      if [ -x "$guess" ]; then
        CONDA_BIN="$guess"
        break
      fi
    done
  fi

  if [ -n "$CONDA_BIN" ]; then
    echo "No standalone Python 3.${MIN_MINOR}+ on this Mac; using conda instead."

    conda_env_prefix() {
      "$CONDA_BIN" env list 2>/dev/null | awk -v name="$CONDA_ENV_NAME" '
        /^#/ { next }
        $1 == name { sub(/\/$/, "", $NF); print $NF; exit }
      '
    }

    ENV_PREFIX="$(conda_env_prefix || true)"

    if [ -n "$ENV_PREFIX" ] && python_ok "${ENV_PREFIX}/bin/python"; then
      : # existing env is fine
    elif [ -n "$ENV_PREFIX" ]; then
      echo "Conda environment '${CONDA_ENV_NAME}' exists but its Python is too old; updating it to ${CONDA_PY_VERSION}..."
      "$CONDA_BIN" install -y -n "$CONDA_ENV_NAME" "python=${CONDA_PY_VERSION}" \
        || fail "Could not update the conda environment '${CONDA_ENV_NAME}'."
    else
      echo "Creating conda environment '${CONDA_ENV_NAME}' with Python ${CONDA_PY_VERSION}..."
      echo "This can take several minutes the first time."
      "$CONDA_BIN" create -y -n "$CONDA_ENV_NAME" "python=${CONDA_PY_VERSION}" \
        || fail "Could not create the conda environment '${CONDA_ENV_NAME}'."
      ENV_PREFIX="$(conda_env_prefix || true)"
    fi

    [ -n "$ENV_PREFIX" ] || fail "Could not locate the conda environment '${CONDA_ENV_NAME}' after creating it."

    # Call the environment's interpreter by full path - no 'conda activate' needed.
    if python_ok "${ENV_PREFIX}/bin/python"; then
      PY_CMD="${ENV_PREFIX}/bin/python"
      ENV_LABEL="conda environment '${CONDA_ENV_NAME}' (Python $(python_version_of "$PY_CMD"))"
    fi
  fi
fi

# ---------------------------------------------------------------------------
# Nothing worked: explain exactly what to do
# ---------------------------------------------------------------------------

if [ -z "$PY_CMD" ]; then
  FOUND_NOTE="none found"
  if command -v python3 >/dev/null 2>&1; then
    FOUND_NOTE="the python3 on this Mac is $(python_version_of python3)"
  fi

  fail "$(cat <<MSG
This app needs Python ${MIN_MAJOR}.${MIN_MINOR} or newer, but ${FOUND_NOTE}.

Pick one of these, then double-click this file again:

  1. Install Python from https://www.python.org/downloads/
     (any version ${MIN_MAJOR}.${MIN_MINOR} or newer)

  2. Or, if you use conda, run this once in Terminal:
     conda create -n ${CONDA_ENV_NAME} python=${CONDA_PY_VERSION} -y
MSG
)"
fi

echo "Using ${ENV_LABEL}."
