#!/usr/bin/env bash
# Thin wrapper around dev.py - see dev.py for the actual logic.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec .venv/bin/python dev.py up "$@"
