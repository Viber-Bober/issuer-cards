"""Own loader for sec.gov: declared User-Agent, at most 4 requests per second, local cache.

The modules in vendor/ import this file as `sec`.
"""
import gzip
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'config.json').read_text())
HOSTS = ('data.sec.gov', 'www.sec.gov')
MIN_INTERVAL = 0.3                       # 3.3 requests per second at most
DEFAULT_AGENT = 'invest-v1 research client (student project)'
_lock = threading.Lock()
_last = [0.0]
stats = {'network': 0, 'cache': 0}


def agent():
    """FILING_UA, else sec_contact.txt next to this file, else a generic client name."""
    contact = ROOT / 'sec_contact.txt'
    if os.getenv('FILING_UA'):
        return os.environ['FILING_UA']
    if contact.exists() and contact.read_text().strip():
        return contact.read_text().strip()
    return DEFAULT_AGENT


def cache(url):
    return ROOT / 'data' / 'cache' / re.sub('[^A-Za-z0-9._-]', '_', url.removeprefix('https://'))


def _wait():
    with _lock:
        pause = _last[0] + MIN_INTERVAL - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        _last[0] = time.monotonic()


CACHE_ONLY = False
blocked = set()


def declared():
    """True when a real contact was set (FILING_UA or sec_contact.txt)."""
    return agent() != DEFAULT_AGENT


def get(url, offline=False, refresh=False):
    """Bytes of a sec.gov document. 403 or 429 stops that host for the rest of the run; only server errors are retried.

    www.sec.gov (filing documents, ticker list) refuses clients that do not name a contact, so without
    one this loader does not even ask it.
    """
    if CACHE_ONLY:
        offline, refresh = True, False
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc not in HOSTS:
        raise ValueError('only https://data.sec.gov and https://www.sec.gov are allowed: ' + url)
    path = cache(url)
    if path.exists() and not refresh:
        stats['cache'] += 1
        return path.read_bytes()
    if offline:
        return None
    if parts.netloc == 'www.sec.gov' and not declared():
        raise RuntimeError('www.sec.gov needs a declared contact: put one line "Name email" into sec_contact.txt, then run again.')
    if parts.netloc in blocked:
        raise RuntimeError(parts.netloc + ' refused an earlier request in this run; not asking again.')
    headers = {'User-Agent': agent(), 'Accept-Encoding': 'gzip', 'Accept': '*/*'}
    for attempt in range(3):
        _wait()
        try:
            stats['network'] += 1
            with urlopen(Request(url, headers=headers), timeout=60) as response:
                data = response.read()
                if response.headers.get('Content-Encoding') == 'gzip':
                    data = gzip.decompress(data)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return data
        except HTTPError as error:
            if error.code in (403, 429):
                blocked.add(parts.netloc)
            if error.code < 500:
                hint = ' Set FILING_UA to your name and contact, and do not retry in a loop.' if error.code in (403, 429) else ''
                raise RuntimeError(f'SEC answered {error.code} for {url}.{hint}') from None
            if attempt == 2:
                raise RuntimeError(f'SEC answered {error.code} for {url}') from None
        except OSError:
            if attempt == 2:
                raise RuntimeError('Download failed for ' + url) from None
        time.sleep(2 ** attempt)


def jget(url, offline=False, refresh=False):
    data = get(url, offline=offline, refresh=refresh)
    if data is None:
        raise FileNotFoundError('not in the local cache: ' + url)
    return json.loads(data)


def submissions_url(cik):
    return f'https://data.sec.gov/submissions/CIK{int(cik):010}.json'


def facts_url(cik):
    return f'https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010}.json'


def company(cik, refresh=False):
    return [jget(facts_url(cik), refresh=refresh), jget(submissions_url(cik), refresh=refresh)]


def archive(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/"
