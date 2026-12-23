#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
CSV_PATH="${PROJECT_DIR}/data/hamilton_lyrics.csv"

cd "${PROJECT_DIR}"

cmd_setup() {
    if [[ ! -d "${VENV_DIR}" ]]; then
        echo "==> Creating virtual environment at ${VENV_DIR}"
        python3 -m venv "${VENV_DIR}"
    else
        echo "==> Virtual environment already exists at ${VENV_DIR}"
    fi
    echo "==> Upgrading pip and installing editable package with dev dependencies"
    "${VENV_DIR}/bin/python" -m pip install --upgrade pip
    "${VENV_DIR}/bin/pip" install -e ".[dev]"
}

cmd_check() {
    echo "==> Checking dataset presence: ${CSV_PATH}"
    if [[ ! -f "${CSV_PATH}" || ! -r "${CSV_PATH}" ]]; then
        echo "ERROR: Dataset not found or not readable: ${CSV_PATH}" >&2
        exit 1
    fi
    echo "==> Byte-compiling src/ and tests/"
    "${VENV_DIR}/bin/python" -m compileall -q src tests
}

cmd_test() {
    echo "==> Running pytest"
    "${VENV_DIR}/bin/pytest" -v
}

cmd_run() {
    echo "==> Launching Hamilton Lyrics Quiz GUI"
    exec "${VENV_DIR}/bin/python" -m gui.app
}

subcommand="${1:-all}"
case "${subcommand}" in
    setup)
        cmd_setup
        ;;
    check)
        cmd_check
        ;;
    test)
        cmd_test
        ;;
    run)
        cmd_run
        ;;
    all)
        cmd_setup
        cmd_check
        cmd_test
        ;;
    *)
        echo "Usage: $0 {setup|check|test|run|all}" >&2
        exit 2
        ;;
esac
