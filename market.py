"""Numbers that are not in the filings: US Treasury yields, the ECB reference rate, share prices if a key is set.

Terms, read 27.12.2026: Treasury rates are a work of the US government; ECB reference rates may be reused when
the ECB is named; Alpha Vantage gives a free key for personal, non-commercial use. No key, no prices.
No other price source is used, and nothing from a broker account is read.
"""
import csv
import io
import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import app

ROOT = app.ROOT
HOSTS = ('home.treasury.gov', 'www.ecb.europa.eu', 'www.alphavantage.co')
TREASURY = ('https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/'
            '{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv')
ECB = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml'


def fetch(url):
    """Bytes from an allowed host. Errors never carry the address: it may hold the price key."""
    host = urlsplit(url).netloc
    try:
        with urlopen(Request(url, headers={'User-Agent': 'issuer-cards research client'}), timeout=30) as response:
            if urlsplit(response.geturl()).netloc not in HOSTS:
                raise ValueError
            data = response.read(5_000_001)
    except (OSError, ValueError):
        raise RuntimeError(host + ' не отвечает') from None
    if len(data) > 5_000_000 or b'<!DOCTYPE' in data[:2000] and b'<html' not in data[:2000].lower():
        raise RuntimeError(host + ': неожиданный ответ')
    return data


def yields(today):
    """{'2 Yr': [(day, percent)], '10 Yr': [...]}, oldest first."""
    rows = []
    for year in (today.year - 1, today.year) if today.month < 3 else (today.year,):
        rows += csv.DictReader(io.StringIO(fetch(TREASURY.format(year=year)).decode('utf-8-sig')))
    out = {}
    for name in ('2 Yr', '10 Yr'):
        points = sorted((datetime.strptime(r['Date'], '%m/%d/%Y').date(), float(r[name]))
                        for r in rows if r.get('Date') and r.get(name))
        if not points:
            raise RuntimeError('Treasury: формат изменился')
        out[name] = points
    return out


def eurusd():
    points = []
    for node in ET.fromstring(fetch(ECB)).iter():
        if node.get('time'):
            points += [(date.fromisoformat(node.get('time')), float(c.get('rate')))
                       for c in node if c.get('currency') == 'USD']
    if not points:
        raise RuntimeError('ECB: формат изменился')
    return sorted(points)


def indicators(today):
    """[(title, unit, points or None, error)] for the summary and the picture."""
    out = []
    try:
        rates = yields(today)
        out += [('Ставка США на 10 лет', '%', rates['10 Yr'][-60:], ''),
                ('Ставка США на 2 года', '%', rates['2 Yr'][-60:], '')]
    except (RuntimeError, ValueError, KeyError) as error:
        out.append(('Ставки США', '%', None, str(error)))
    try:
        out.append(('Евро в долларах (ЕЦБ)', '$', eurusd()[-60:], ''))
    except (RuntimeError, ValueError, ET.ParseError) as error:
        out.append(('Евро в долларах (ЕЦБ)', '$', None, str(error)))
    return out


def price_key():
    """Read by the program only; never printed."""
    if os.environ.get('ALPHAVANTAGE_KEY'):
        return os.environ['ALPHAVANTAGE_KEY'].strip()
    for name in (ROOT / '.env', os.environ.get('NOTIFY_ENV')):
        if name and Path(name).exists():
            for line in Path(name).read_text().splitlines():
                if line.startswith('ALPHAVANTAGE_KEY='):
                    return line.split('=', 1)[1].strip()
    return ''


def prices(ticker, key, today, pause=1.2):
    """Daily closes, oldest first. One request per ticker per day (the free key allows 25 a day)."""
    path = ROOT / 'data' / 'prices' / f'{ticker}_{today}.json'
    if path.exists():
        data = json.loads(path.read_text())
    else:
        time.sleep(pause)
        data = json.loads(fetch('https://www.alphavantage.co/query?' + urlencode(
            dict(function='TIME_SERIES_DAILY', symbol=ticker, apikey=key))))
    series = data.get('Time Series (Daily)')
    if not series:
        raise RuntimeError('цены не получены: неверный ключ, тикер или дневной лимит')
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict([('Time Series (Daily)', series)])))
    return sorted((date.fromisoformat(d), float(v['4. close'])) for d, v in series.items())


def moved(points, sessions=21, splits=()):
    """Change over the last `sessions` trading days, with share splits and stock dividends taken out."""
    if len(points) <= sessions:
        return None
    since, start = points[-1 - sessions]
    for day, factor in splits:
        if since < day <= points[-1][0] and factor > 0:
            start /= factor
    return points[-1][1] / start - 1


def splits(ticker, key, today, pause=1.2):
    """[(day, factor)] of share splits. One request per ticker per week."""
    path = ROOT / 'data' / 'prices' / f'{ticker}_splits_{today:%G-%V}.json'
    if path.exists():
        rows = json.loads(path.read_text())
    else:
        time.sleep(pause)
        rows = json.loads(fetch('https://www.alphavantage.co/query?' + urlencode(
            dict(function='SPLITS', symbol=ticker, apikey=key)))).get('data')
        if not isinstance(rows, list):
            raise RuntimeError('дробления не получены')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows))
    return [(date.fromisoformat(r['effective_date']), float(r['split_factor'])) for r in rows]


def limits():
    """The thresholds of price moves, in percent; one file next to the program."""
    return json.loads((Path(__file__).resolve().parent / 'price_moves.json').read_text())


def shown(x):
    """The whole percent the owner reads; thresholds are checked against this same number."""
    return int(f'{abs(x) * 100:.0f}')


def movement(points, bench=(), share_splits=()):
    """Day, week and month against the thresholds, next to the whole market over the same days."""
    lim, rows = limits(), []
    for window, sessions, name in (('день', 1, 'day'), ('неделю', 5, 'week'), ('месяц', 21, 'month')):
        x = moved(points, sessions, share_splits)
        if x is not None:
            rows.append(dict(window=window, move=x, market=moved(bench, sessions) if bench else None,
                             since=points[-1 - sessions][0], size=shown(x) / lim[name]))
    big = max((r for r in rows if r['size'] >= 1 - 1e-9), key=lambda r: r['size'], default=None)
    month = next((r for r in rows if r['window'] == 'месяц'), None)
    notable = month if not big and month and shown(month['move']) >= lim['noticeable'] else None
    return dict(all=rows, big=big, month=month, notable=notable)
