#!/usr/bin/env bash
# run_pad.sh — arranca notemap_pad (libnotemap → gamepad virtual NES)
#
#   bash run_pad.sh                    # con guitarra (entrada por defecto: ME-25)
#   bash run_pad.sh --list-devices     # ver entradas de audio disponibles
#   bash run_pad.sh --dry-run          # simular sin crear gamepad
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
exec python3 notemap_pad.py "$@"
