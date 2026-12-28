#!/bin/bash
# The Telegram assistant starts at login, restarts if it stops and sends the summary once a day after 08:00.
#   bash scripts/install_bot.sh PATH_TO_.env [FOLDER]   FOLDER gets a copy of portfolio.md and portfolio.docx
#   FOLDER = onedrive: the InvestCopilot folder inside the OneDrive of this Mac
#   bash scripts/install_bot.sh --off                   stop it and turn autostart off
# For macOS. Log: out/bot.log
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=local.invest.bot
AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/$LABEL.plist"
GUI="gui/$(id -u)"
die() { echo "$*" >&2; exit 1; }
stop() {  # bootout can return before the job is gone, so wait for it
  launchctl bootout "$GUI/$LABEL" 2>/dev/null || true
  for _ in $(seq 1 30); do launchctl print "$GUI/$LABEL" >/dev/null 2>&1 || return 0; sleep 1; done
  die "Cannot stop $LABEL"
}
[ "$(uname -s)" = Darwin ] || die "This script is for macOS."
if [ "${1:-}" = --off ]; then
  stop
  if [ -f "$PLIST" ]; then mv -f "$PLIST" "$PLIST.off"; fi
  echo "Stopped. Autostart is off."
  exit 0
fi
[ -f "${1:-}" ] || die "Usage: bash scripts/install_bot.sh PATH_TO_.env [FOLDER] | --off"
ENVFILE="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
OUT="${2:-}"
if [ "$OUT" = onedrive ]; then
  OUT=""
  for d in "$HOME/Library/CloudStorage/OneDrive"*; do [ -d "$d" ] && { OUT="$d/InvestCopilot"; break; }; done
  [ -n "$OUT" ] || die "No OneDrive folder in $HOME/Library/CloudStorage"
  mkdir -p "$OUT"
fi
[ -z "$OUT" ] || [ -d "$OUT" ] || die "No such folder: $OUT"
case "$ROOT" in
  "$HOME/Desktop/"*|"$HOME/Documents/"*|"$HOME/Downloads/"*)
    die "Move the project out of Desktop, Documents and Downloads first: macOS blocks autostart there." ;;
esac
PY="$(python3 -c 'import sys; print(sys.executable)')"
mkdir -p "$AGENTS" "$ROOT/out"
"$PY" - "$PLIST" "$ROOT" "$ENVFILE" "$OUT" <<'PY'
import os, plistlib, sys
plist, root, env, out = sys.argv[1:5]
at = os.environ.get('BOT_AT')   # empty: n8n is the daily schedule, the assistant only answers
args = [sys.executable, '-u', root + '/invest.py', 'bot', '--env', env] + ([] if at is None else ['--at', at]) + (['--out', out] if out else [])
with open(plist, 'wb') as f:
    plistlib.dump(dict(Label='local.invest.bot', ProgramArguments=args, WorkingDirectory=root, RunAtLoad=True,
                       KeepAlive=True, ThrottleInterval=60, StandardOutPath=root + '/out/bot.log',
                       StandardErrorPath=root + '/out/bot.log',
                       EnvironmentVariables=dict(PATH='/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin')), f)
PY
stop
pkill -f "invest.py bot" 2>/dev/null || true   # only one program may read the bot: close the one in Terminal
launchctl bootstrap "$GUI" "$PLIST"
sleep 5
launchctl print "$GUI/$LABEL" | grep -E "^[[:space:]]*(state|pid) =" || true
tail -n 3 "$ROOT/out/bot.log" 2>/dev/null || true
echo "Checking the picture and free questions (about a minute, nothing is sent)..."
( cd "$ROOT" && "$PY" -B - "$ENVFILE" "$OUT" <<'PY' | tee "$ROOT/out/check.txt"
import sys
sys.path.insert(0, '.')
import bot, summary
bot.contact_from(sys.argv[1])
try:
    data = summary.collect(bot.portfolio(), get=bot.firm)
    if sys.argv[2]:
        files = summary.copilot_file(data, summary.happened(data, summary.since(data, keep=False)), sys.argv[2])
        print('Копия для Copilot:', ', '.join(map(str, files[1:])) or 'НЕ записана')
    print('Картинка сводки: ' + ('построена, out/summary.png' if summary.render(data) else 'НЕ построена, нужен Google Chrome'))
except Exception as error:
    print('Картинка сводки: НЕ построена:', type(error).__name__)
try:
    bot.codex('Верни только JSON {"ok": true}. Ничего не запускай.', timeout=90)
    print('Свободные вопросы (Codex): работают')
except bot.ModelDown as error:
    print('Свободные вопросы (Codex): НЕ работают:', error)
PY
) || true
echo "Done. The assistant now starts by itself. To stop: bash scripts/install_bot.sh --off"
