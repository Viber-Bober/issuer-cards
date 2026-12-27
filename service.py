"""Local service for n8n, 127.0.0.1 only. POST /daily builds the cards, POST /notify reports changes.

n8n does the timing and catches failures; all computing stays in Python.
"""
import contextlib
import io
import json
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import app
import cards
import notify

ROOT = app.ROOT
PORT = 8766


def log(entry):
    (ROOT / 'out').mkdir(exist_ok=True)
    with open(ROOT / 'out' / 'service_log.jsonl', 'a') as f:
        f.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'), **entry)) + '\n')


def daily(body):
    with contextlib.redirect_stdout(io.StringIO()):
        s = cards.daily(refresh=bool(body.get('refresh', True)))
    log(dict(step='daily', built=s['built'], total=s['total'], changed=s['changed'], failed=len(s['failed'])))
    if not s['built']:
        raise RuntimeError('no card was built')
    try:
        import bot
        bot.copilot()
        log(dict(step='copilot', written=True))
    except Exception as failure:                          # the cards are already built
        log(dict(step='copilot', failed=type(failure).__name__))
    return s


def send(body):
    result = notify.send(notify.message(body))
    log(dict(step='notify', **result))
    return result


def error(body):
    log(dict(step='error', detail=str(body.get('error', body))[:500]))
    return dict(logged=True)


ROUTES = {'/daily': daily, '/notify': send, '/error': error}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # out/service_log.jsonl is the log

    def reply(self, code, data):
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.reply(200, dict(ok=True)) if self.path == '/health' else self.reply(404, {})

    def do_POST(self):
        # n8n sends no Origin; a web page open in the browser always does.
        if self.headers.get('Origin') or self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            return self.reply(403, dict(error='local calls only'))
        if self.path not in ROUTES:
            return self.reply(404, dict(error='unknown path'))
        try:
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length) or b'{}')
            result = ROUTES[self.path](body)
        except Exception as failure:
            log(dict(step=self.path, failed=type(failure).__name__))
            return self.reply(500, dict(error=type(failure).__name__))
        self.reply(200, result)


def serve(port=PORT):
    HTTPServer(('127.0.0.1', port), Handler).serve_forever()


if __name__ == '__main__':
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else PORT)
