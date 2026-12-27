#!/bin/bash
# Installs n8n and the card service of invest_v1 (no sudo), 127.0.0.1 only, autostart at login.
#   bash scripts/install_n8n.sh         install or update, import and publish the workflow, start both
#   bash scripts/install_n8n.sh --off   stop both and turn autostart off (nothing is deleted)
# Must run with the bash 3.2 and the tools that ship with macOS.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOCAL="$ROOT/.local"; APP="$LOCAL/n8n"; DATA="$LOCAL/n8n-data"
AGENTS="$HOME/Library/LaunchAgents"
GUI="gui/$(id -u)"
LABELS="local.invest.service local.invest.n8n"
N8N_VERSION="${N8N_VERSION:-2.49.9}"   # npm tag "stable" on 2026-12-26
die() { echo "$*" >&2; exit 1; }

stop() {  # bootout can return before the job is gone, so wait for it
  launchctl bootout "$GUI/$1" 2>/dev/null || true
  for _ in $(seq 1 30); do launchctl print "$GUI/$1" >/dev/null 2>&1 || return 0; sleep 1; done
  die "Cannot stop $1"
}

case "${1:-}" in
  "") ;;
  --off)
    for L in $LABELS; do
      stop "$L"
      if [ -f "$AGENTS/$L.plist" ]; then mv -f "$AGENTS/$L.plist" "$AGENTS/$L.plist.off"; fi
    done
    echo "Stopped. Autostart is off."
    exit 0 ;;
  *) die "Usage: bash scripts/install_n8n.sh [--off]" ;;
esac

[ "$(uname -s)" = Darwin ] || die "This script is for macOS."
case "$ROOT" in
  "$HOME/Desktop/"*|"$HOME/Documents/"*|"$HOME/Downloads/"*)
    die "Move the project out of Desktop, Documents and Downloads first: macOS blocks autostart there." ;;
esac

# Python 3.9+ for service.py. /usr/bin/python3 is only a stub until Command Line Tools are installed.
PY="$(command -v python3 || true)"
if [ "$PY" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then PY=""; fi
{ [ -n "$PY" ] && "$PY" -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 9))'; } \
  || die "Python 3.9+ is needed. Run: xcode-select --install"
PY="$("$PY" -c 'import sys; print(sys.executable)')"

mkdir -p "$APP" "$DATA" "$AGENTS"
node_ok() { command -v node >/dev/null && node -e 'process.exit(process.versions.node.split(".")[0]==="24"?0:1)'; }
if [ -x "$LOCAL/node/bin/node" ]; then export PATH="$LOCAL/node/bin:$PATH"; fi
if ! node_ok; then
  # Official Node 24 LTS into .local/node, checksum verified; the system is not touched.
  BASE=https://nodejs.org/dist/latest-v24.x
  ARCH=$([ "$(uname -m)" = arm64 ] && echo arm64 || echo x64)
  LINE=$(curl -fsSL "$BASE/SHASUMS256.txt" | grep "darwin-$ARCH.tar.gz")
  FILE=${LINE##* }
  curl -fsSL "$BASE/$FILE" -o "$LOCAL/$FILE"
  (cd "$LOCAL" && echo "$LINE" | shasum -a 256 -c -)
  mkdir -p "$LOCAL/node" && tar -xzf "$LOCAL/$FILE" -C "$LOCAL/node" --strip-components=1
  export PATH="$LOCAL/node/bin:$PATH"
fi
NODE="$(command -v node)"

# Recent npm runs install scripts only for listed packages; n8n needs these two native modules.
printf '%s\n' '{"private":true,"allowScripts":{"sqlite3":true,"isolated-vm":true}}' > "$APP/package.json"
npm install --prefix "$APP" --no-audit --no-fund "n8n@$N8N_VERSION"
npm rebuild --prefix "$APP" sqlite3 isolated-vm
(cd "$APP" && "$NODE" -e 'require("sqlite3"); require("isolated-vm")') \
  || die "n8n native modules did not build. Run: xcode-select --install, then this script again."
BIN="$APP/node_modules/n8n/bin/n8n"

export N8N_USER_FOLDER="$DATA" N8N_LISTEN_ADDRESS=127.0.0.1 N8N_HOST=127.0.0.1 N8N_PORT=5680 N8N_RUNNERS_BROKER_PORT=5681 \
  N8N_RUNNERS_BROKER_LISTEN_ADDRESS=127.0.0.1 N8N_SECURE_COOKIE=false \
  N8N_DIAGNOSTICS_ENABLED=false N8N_VERSION_NOTIFICATIONS_ENABLED=false

# Stop first: the command line writes to the database, n8n reads it at start.
for L in $LABELS; do stop "$L"; done
"$NODE" "$BIN" import:workflow --input="$ROOT/n8n/daily_cards.json"
"$NODE" "$BIN" publish:workflow --id=investDailyCards01

agent() {  # label, log name, program and arguments
  local label="$1" log="$LOCAL/$2.log" file="$AGENTS/$1.plist" a v
  shift 2
  {
    echo '<?xml version="1.0" encoding="UTF-8"?>'
    echo '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    echo '<plist version="1.0"><dict>'
    echo "<key>Label</key><string>$label</string>"
    echo '<key>ProgramArguments</key><array>'
    for a in "$@"; do echo "<string>$a</string>"; done
    echo '</array>'
    echo '<key>EnvironmentVariables</key><dict>'
    echo "<key>PATH</key><string>$(dirname "$NODE"):/usr/bin:/bin</string>"
    for v in N8N_USER_FOLDER N8N_LISTEN_ADDRESS N8N_HOST N8N_PORT N8N_RUNNERS_BROKER_LISTEN_ADDRESS \
             N8N_RUNNERS_BROKER_PORT N8N_SECURE_COOKIE N8N_DIAGNOSTICS_ENABLED N8N_VERSION_NOTIFICATIONS_ENABLED; do
      echo "<key>$v</key><string>${!v}</string>"
    done
    echo '</dict>'
    echo "<key>WorkingDirectory</key><string>$ROOT</string>"
    echo '<key>RunAtLoad</key><true/><key>KeepAlive</key><true/>'
    echo "<key>StandardOutPath</key><string>$log</string>"
    echo "<key>StandardErrorPath</key><string>$log</string>"
    echo '</dict></plist>'
  } > "$file"
  plutil -lint "$file" >/dev/null
  launchctl enable "$GUI/$label"
  launchctl bootstrap "$GUI" "$file"
}
agent local.invest.service service "$PY" -B "$ROOT/service.py"
agent local.invest.n8n n8n "$NODE" "$BIN" start

up() { for _ in $(seq 1 90); do curl -s -o /dev/null "$1" && return 0; sleep 2; done; return 1; }
up http://127.0.0.1:8766/health || die "service.py does not answer, see $LOCAL/service.log"
up http://127.0.0.1:5680/healthz || die "n8n does not answer, see $LOCAL/n8n.log"

[ -s "$ROOT/sec_contact.txt" ] || echo "No sec_contact.txt: annual report texts cannot be downloaded (put one line: Name email)."
[ -f "$ROOT/.env" ] || echo "No .env with TELEGRAM_TOKEN and TELEGRAM_CHAT_ID: notices go to out/outbox.txt."
echo "Running: n8n http://127.0.0.1:5680 (create your local account now), card service 127.0.0.1:8766."
echo "Workflow: Invest - daily SEC cards, every day at 07:13 Prague time."
echo "Turn off: bash scripts/install_n8n.sh --off"
