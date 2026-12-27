"""One Telegram message about new filings. Without .env nothing is sent: the text goes to out/outbox.txt.

.env (next to this file, filled by the owner, never committed):
  TELEGRAM_TOKEN=...
  TELEGRAM_CHAT_ID=...
Only public SEC facts are sent: no prices, no holdings.
"""
import json
import os
from datetime import datetime, timezone
import http.client
import re
import tempfile
from contextlib import contextmanager
import fcntl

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


class Conflict(RuntimeError):
    pass


def telegram(token, method, **params):
    # Direct connections only. Never follow redirects or report the request URL.
    local = re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})/?', os.getenv('TELEGRAM_BASE_URL', ''))
    status = 0
    try:
        conn = (http.client.HTTPConnection('127.0.0.1', int(local[1]), timeout=15) if local
                else http.client.HTTPSConnection('api.telegram.org', timeout=15))
        conn.set_debuglevel(0)
        try:
            conn.request('POST', f'/bot{token}/{method}', json.dumps(params).encode(),
                         {'Content-Type': 'application/json'})
            response = conn.getresponse()
            status = response.status
            if status == 200:
                data = json.load(response)
                if data.get('ok') is True:
                    return data.get('result')
        finally:
            conn.close()
    except Exception:
        pass
    if status == 409:
        raise Conflict('Telegram conflict')
    raise RuntimeError('Telegram delivery failed')


def atomic_write(path, text):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf-8') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def queue_path():
    return ROOT / 'data' / 'pending_notices.json'


@contextmanager
def queue():
    path = queue_path()
    path.parent.mkdir(exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = json.loads(path.read_text()) if path.exists() else []
        yield path, pending


def deliver(env, text):
    telegram(env['TELEGRAM_TOKEN'].strip(), 'sendMessage', chat_id=env['TELEGRAM_CHAT_ID'].strip(),
             text=text, disable_web_page_preview=True)


def flush():
    try:
        env = settings()
        if not env.get('TELEGRAM_TOKEN') or not env.get('TELEGRAM_CHAT_ID'):
            return
        with queue() as (path, pending):
            while pending:
                deliver(env, pending[0])
                pending.pop(0)
                atomic_write(path, json.dumps(pending))
    except Exception:
        return  # Keep the failed item and the rest for the next run.


def send(text):
    with queue() as (path, pending):
        try:
            env = settings()
            configured = bool(env.get('TELEGRAM_TOKEN') and env.get('TELEGRAM_CHAT_ID'))
            if configured:
                deliver(env, text)
        except Exception:
            if text not in pending:
                atomic_write(path, json.dumps((pending + [text])[-20:]))
            raise RuntimeError('Telegram delivery failed') from None
        if not configured:
            if text not in pending:
                atomic_write(path, json.dumps((pending + [text])[-20:]))
                (ROOT / 'out').mkdir(exist_ok=True)
                with open(ROOT / 'out' / 'outbox.txt', 'a') as f:
                    f.write(f'--- {datetime.now(timezone.utc).isoformat(timespec="seconds")} (not sent: no .env)\n{text}\n')
            return dict(sent=0, reason='no Telegram settings; queued')
        if text in pending:
            pending.remove(text)
            atomic_write(path, json.dumps(pending))
    flush()
    return dict(sent=1)
