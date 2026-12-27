"""One Telegram message about new filings. Without .env nothing is sent: the text goes to out/outbox.txt.

.env (next to this file, filled by the owner, never committed):
  TELEGRAM_TOKEN=...
  TELEGRAM_CHAT_ID=...
Only public SEC facts are sent: no prices, no holdings.
"""
import json
import os
from datetime import datetime, timezone
from urllib.request import Request, urlopen

import app

ROOT = app.ROOT


def message(summary):
    lines = [f"SEC cards {summary['data_date']}: {summary['built']} of {summary['total']} built."]
    for c in summary.get('changes', [])[:10]:
        r = c.get('report') or {}
        what = f"new {r.get('form')} filed {r.get('filed')}" if c.get('new_report') else 'result changed'
        lines.append(f"{c['ticker']}: {what}, rule {c['rule_before']} -> {c['rule_now']}. {r.get('url', '')}")
    if summary.get('failed'):
        lines.append(f"Failed: {len(summary['failed'])}.")
    lines.append('Illustrative rules, not investment advice.')
    return '\n'.join(lines)[:4000]


def settings():
    path = ROOT / '.env'
    if not path.exists():
        return {}
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line)


def send(text):
    env = settings()
    if not env.get('TELEGRAM_TOKEN') or not env.get('TELEGRAM_CHAT_ID'):
        (ROOT / 'out').mkdir(exist_ok=True)
        with open(ROOT / 'out' / 'outbox.txt', 'a') as f:
            f.write(f'--- {datetime.now(timezone.utc).isoformat(timespec="seconds")} (not sent: no .env)\n{text}\n')
        return dict(sent=0, reason='no Telegram settings; written to out/outbox.txt')
    base = os.getenv('TELEGRAM_BASE_URL', 'https://api.telegram.org')
    body = json.dumps(dict(chat_id=env['TELEGRAM_CHAT_ID'].strip(), text=text, disable_web_page_preview=True))
    request = Request(f"{base}/bot{env['TELEGRAM_TOKEN'].strip()}/sendMessage", body.encode(),
                      {'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=15) as response:
            ok = json.load(response)['ok']
    except Exception as error:  # the address holds the token, so the error is not passed on
        raise RuntimeError('Telegram delivery failed: ' + type(error).__name__) from None
    return dict(sent=int(ok))
