#!/usr/bin/env bash
set -e

BASE="/media/internet/Ariva_dysk/argos"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$BASE/venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    echo "Nie znaleziono Pythona ze środowiska: $PYTHON"
    echo "Sprawdź, czy dysk zewnętrzny jest zamontowany."
    read -r -p "Naciśnij Enter, aby zamknąć..."
    exit 1
fi

export XDG_DATA_HOME="$BASE/data"
export HF_HOME="$BASE/huggingface"
export TMPDIR="$BASE/tmp"
export PIP_CACHE_DIR="$BASE/pip_cache"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1

mkdir -p "$XDG_DATA_HOME" "$HF_HOME" "$TMPDIR" "$PIP_CACHE_DIR"

exec "$PYTHON" "$SCRIPT_DIR/napisy_gui.py"
