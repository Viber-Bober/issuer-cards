#!/bin/bash
# The whole Mac part with one command: n8n is the one daily schedule, the Telegram assistant answers.
#   bash scripts/install_mac.sh PATH_TO_.env [FOLDER|onedrive]
# FOLDER gets a copy of the file for the assistant; onedrive means InvestCopilot inside the OneDrive of this Mac.
# Turn off: bash scripts/install_n8n.sh --off; bash scripts/install_bot.sh --off
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
die() { echo "$*" >&2; exit 1; }
[ -f "${1:-}" ] || die "Usage: bash scripts/install_mac.sh PATH_TO_.env [FOLDER|onedrive]"
ENVFILE="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
OUT="${2:-}"
if [ "$OUT" = onedrive ]; then
  OUT=""
  for d in "$HOME/Library/CloudStorage/OneDrive"*; do [ -d "$d" ] && { OUT="$d/InvestCopilot"; break; }; done
  [ -n "$OUT" ] || die "No OneDrive folder in $HOME/Library/CloudStorage"
  mkdir -p "$OUT"
fi
[ -z "$OUT" ] || [ -d "$OUT" ] || die "No such folder: $OUT"
bash "$ROOT/scripts/install_n8n.sh" "$ENVFILE" "$OUT"
BOT_AT= bash "$ROOT/scripts/install_bot.sh" "$ENVFILE" "$OUT"
