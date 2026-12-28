"""SEC filings -> metrics (vendor/) -> rules S1-S4 (vendor/) -> one card per firm, plus history."""
from contextlib import closing
import notify
import hashlib
import html
import json
import sqlite3
import time
from datetime import date, timedelta

import app  # puts vendor/ on the path
import sec
import dossier
import models
import supplier_cards

# The reused Ohlson code has the price index up to 2024. The 2025 value is not loaded (not a sec.gov source),
# so 2024 stands in for it. The effect on the score is about 0.01; every card says so.
CPI_STAND_IN = 2025 not in models.CPI
if CPI_STAND_IN:
    models.CPI[2025] = models.CPI[2024]

ROOT = app.ROOT
CARDS = ROOT / 'cards'
HISTORY = ROOT / 'data' / 'cards.sqlite'
REPORTS = ('10-K', '10-Q')


def today():
    return app.now().date().isoformat()


def tickers():
    data = sec.jget('https://www.sec.gov/files/company_tickers.json')
    return {row['ticker']: f"{int(row['cik_str']):010}" for row in data.values()}


def to_cik(who):
    who = str(who).strip().upper()
    if who.isdigit():
        return f'{int(who):010}'
    table = tickers()
    if who not in table:
        raise KeyError('SEC has no ticker ' + who)
    return table[who]


def reports(subs, forms=REPORTS):
    """Filings of the annual and quarterly kind, newest first."""
    r = subs['filings']['recent']
    cik = subs['cik']
    for i, form in enumerate(r['form']):
        if form in forms:
            accn = r['accessionNumber'][i]
            yield dict(form=form, filed=r['filingDate'][i], period_end=r['reportDate'][i] if form in REPORTS else None, accn=accn,
                       url=sec.archive(cik, accn) + r['primaryDocument'][i])


def load(cik, refresh=False, known_report=None):
    """(companyfacts, submissions). Facts are downloaded again only when a new report appeared."""
    subs = sec.jget(sec.submissions_url(cik), refresh=refresh)
    newest = next(reports(subs), None)
    path = sec.cache(sec.facts_url(cik))
    stale = not path.exists() or (refresh and (
        time.time() - path.stat().st_mtime > 7 * 86400 or (newest and newest['accn'] != known_report)))
    return sec.jget(sec.facts_url(cik), refresh=stale), subs


def derive(source):
    """Adds DerivedGrossProfit = revenue - cost of revenue where the filer tags no GrossProfit.

    The new tag name stays visible in every formula that uses it.
    """
    gaap = source.get('facts', {}).get('us-gaap', {})

    def usd(tag):
        return gaap.get(tag, {}).get('units', {}).get('USD', [])

    reported = {(x.get('start'), x['end']) for x in usd('GrossProfit')}
    costs = {}
    for tag in ('CostOfGoodsAndServicesSold', 'CostOfRevenue', 'CostOfGoodsSold'):
        for x in usd(tag):
            costs.setdefault((x.get('start'), x['end'], x['accn']), x['val'])
    rows, seen = [], set()
    for tag in sec.CONFIG['flows']['revenue']:
        for x in usd(tag):
            key = (x.get('start'), x['end'], x['accn'])
            if key in costs and key[:2] not in reported and key not in seen:
                seen.add(key)
                rows.append(dict(x, val=x['val'] - costs[key]))
    if rows:
        gaap['DerivedGrossProfit'] = dict(units=dict(USD=rows))
    derive_from_definitions(gaap)
    return source


def derive_from_definitions(gaap):
    """Four figures that follow from other filed figures by definition. Only periods without a filed value get one.

    Operating cash flow = continuing + discontinued operations (discontinued counts as 0 only if none is filed).
    SG&A = selling and marketing + general and administrative (both filed in the same report).
    Equity = equity including noncontrolling interest, where no noncontrolling interest is filed for that date.
    Shares outstanding = shares issued - common shares in treasury (both filed in the same report).
    """
    def rows(tag, unit='USD'):
        return gaap.get(tag, {}).get('units', {}).get(unit, [])

    def when(x):
        return x.get('start'), x['end']

    def add(tag, unit, new):
        if new:
            gaap.setdefault(tag, dict(units={})).setdefault('units', {}).setdefault(unit, []).extend(new)

    filed = {when(x) for x in rows('NetCashProvidedByUsedInOperatingActivities')}
    gone = {(*when(x), x['accn']): x['val'] for x in rows('CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations')}
    add('DerivedNetCashProvidedByUsedInOperatingActivities', 'USD', [
        dict(x, val=x['val'] + gone.get((*when(x), x['accn']), 0))
        for x in rows('NetCashProvidedByUsedInOperatingActivitiesContinuingOperations') if when(x) not in filed])

    filed = {when(x) for x in rows('SellingGeneralAndAdministrativeExpense')}
    general = {(*when(x), x['accn']): x['val'] for x in rows('GeneralAndAdministrativeExpense')}
    add('DerivedSellingGeneralAndAdministrativeExpense', 'USD', [
        dict(x, val=x['val'] + general[(*when(x), x['accn'])]) for x in rows('SellingAndMarketingExpense')
        if when(x) not in filed and (*when(x), x['accn']) in general])

    filed = {x['end'] for tag in ('StockholdersEquity', 'MinorityInterest') for x in rows(tag)}
    add('DerivedStockholdersEquity', 'USD', [
        dict(x) for x in rows('StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest')
        if x['end'] not in filed])

    # the reused loader reads share counts under this one tag only; the card says which dates are derived
    filed = {x['end'] for x in rows('CommonStockSharesOutstanding', 'shares')}
    treasury = {(x['end'], x['accn']): x['val'] for x in rows('TreasuryStockCommonShares', 'shares')}
    new = [dict(x, val=x['val'] - treasury[(x['end'], x['accn'])]) for x in rows('CommonStockSharesIssued', 'shares')
           if x['end'] not in filed and (x['end'], x['accn']) in treasury]
    add('CommonStockSharesOutstanding', 'shares', new)
    if new:
        gaap['CommonStockSharesOutstanding']['derived_ends'] = sorted({x['end'] for x in new})


def derived_inputs(d, source):
    """Which derived figures the formulas of this card really used, as sentences."""
    shares = source.get('facts', {}).get('us-gaap', {}).get('CommonStockSharesOutstanding', {}).get('derived_ends', [])
    names = dict(DerivedGrossProfit='gross profit = revenue - cost of revenue',
                 DerivedNetCashProvidedByUsedInOperatingActivities='operating cash flow = continuing + discontinued operations',
                 DerivedSellingGeneralAndAdministrativeExpense='SG&A = selling and marketing + general and administrative',
                 DerivedStockholdersEquity='equity = total equity (no noncontrolling interest filed)')
    used = {i for m in d['models'] if 'value' in m for i in m['ids']}
    used |= {i for s in d['signals'] if 'value' in s for i in s['ids']}
    refs = {m['id']: m['ids'] for m in d['metrics']}
    used = {j for i in used for j in refs.get(i, [i])}
    found = set()
    for f in d['facts']:
        if f['id'] not in used:
            continue
        if f['tag'] in names:
            found.add(names[f['tag']])
        elif f['tag'] == 'CommonStockSharesOutstanding' and f['end'] in shares:
            found.add('shares outstanding = shares issued - shares in treasury')
    return sorted(found)


def build_dossier(cik, source, subs, cutoff, context=True):
    known = [k for k, v in sec.CONFIG.items() if isinstance(v, str) and v.isdigit() and int(v) == int(cik)]
    name = (subs.get('tickers') or known or ['CIK' + str(int(cik))])[0]
    sec.CONFIG[name] = f'{int(cik):010}'
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    try:
        return dossier.build(db, name, cutoff, source, subs, context=context)
    finally:
        db.close()


def rows_by_period(d):
    rows = {}
    for m in d['metrics']:
        rows.setdefault(m['end'], {})[m['name']] = m['value']
    return rows


def earnings_vs_cash(d, threshold=None):
    """(net income - free cash flow) / assets for the latest year, if it ended within 18 months."""
    oldest = (date.fromisoformat(d['cutoff']) - timedelta(days=550)).isoformat()
    for end, r in sorted(rows_by_period(d).items(), reverse=True):
        if end >= oldest and all(k in r for k in ('net_income', 'ocf', 'capex', 'assets')) and r['assets']:
            gap = (r['net_income'] - (r['ocf'] - r['capex'])) / r['assets']
            return dict(period_end=end, net_income=r['net_income'], free_cash_flow=r['ocf'] - r['capex'],
                        assets=r['assets'], gap_to_assets=round(gap, 4), threshold=threshold,
                        flagged=None if threshold is None else gap >= threshold)
    return None


def screen_threshold():
    path = ROOT / 'out' / 'screen.json'
    return json.loads(path.read_text())['current']['threshold_gap'] if path.exists() else None


def make_card(d, subs, cutoff, threshold=None):
    v, result, flags, equity = supplier_cards.firm_result(d)
    models = {m['name']: m for m in d['models']}
    found = list(reports(subs))
    latest = next(iter(found), None)
    annual = next((r for r in found if r['form'] == '10-K'), None)

    def number(model, key):
        x = models.get(model, {}).get(key)
        return None if x is None else round(x, 4)

    z = v["Altman Z''"][0]
    card = dict(ticker=d['ticker'], name=subs.get('name'), cik=f"{int(subs['cik']):010}", sic=subs.get('sic'),
                data_date=cutoff, latest_report=latest, annual_report=annual,
                rule=result.split(':')[0], result=result, flags=flags, equity_usd=equity,
                altman_z2=None if z is None else float(z), ohlson_p=number('Ohlson O', 'p'),
                zmijewski_p=number('Zmijewski X', 'p'), beneish_m=number('Beneish M', 'value'),
                piotroski_f=models.get('Piotroski F', {}).get('value'),
                insolvency_filings_1y=int(v['Insolvency-type 8-K filings'][0]),
                earnings_vs_cash=earnings_vs_cash(d, threshold),
                derived_inputs=d.get('derived_inputs', []),
                indicators={k: dict(value=a, note=b) for k, (a, b) in v.items()})
    card['sha256'] = hashlib.sha256(json.dumps(card, sort_keys=True).encode()).hexdigest()
    return card


def card_text(d, card):
    head = []
    if card.get('derived_inputs'):
        head.append('Derived from filed figures: ' + '; '.join(card['derived_inputs']) + '.')
    if CPI_STAND_IN and card['ohlson_p'] is not None:
        head.append('Ohlson uses the 2024 price index in place of 2025 (approximation).')
    if card['latest_report']:
        r = card['latest_report']
        head.append(f"Latest report: {r['form']} filed {r['filed']}, period end {r['period_end']}. {r['url']}")
    else:
        head.append('Latest report: no 10-K or 10-Q found.')
    e = card['earnings_vs_cash']
    if e:
        line = f"Earnings minus free cash flow, share of assets ({e['period_end']}): {e['gap_to_assets']:+.1%}"
        if e['flagged'] is not None:
            line += f"; flag if at least {e['threshold']:+.1%} -> {'FLAG' if e['flagged'] else 'no flag'}"
        head.append(line)
    return supplier_cards.firm_card(d, card['name']) + '\n' + '\n'.join(head) + '\n'


def remember(card):
    db = sqlite3.connect(HISTORY)
    db.execute('PRAGMA journal_mode=TRUNCATE')  # no journal file has to be deleted afterwards
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS card(data_date, ticker, rule, report_accn, body, '
                   'PRIMARY KEY(data_date, ticker))')
        db.execute('INSERT OR REPLACE INTO card VALUES(?,?,?,?,?)', (
            card['data_date'], card['ticker'], card['rule'],
            (card['latest_report'] or {}).get('accn'), json.dumps(card)))
    db.close()


def previous(cik):
    for path in CARDS.glob('*.json'):
        card = json.loads(path.read_text())
        if card['cik'] == cik:
            return card


def one(cik, cutoff, refresh, threshold, save_dossier=True):
    old = previous(cik)
    source, subs = load(cik, refresh, ((old or {}).get('latest_report') or {}).get('accn'))
    d = build_dossier(cik, derive(source), subs, cutoff)
    d['derived_inputs'] = derived_inputs(d, source)
    card = make_card(d, subs, cutoff, threshold)
    CARDS.mkdir(exist_ok=True)
    (CARDS / f"{card['ticker']}.json").write_text(json.dumps(card, indent=1))
    (CARDS / f"{card['ticker']}.txt").write_text(card_text(d, card))
    if save_dossier:
        dossier.save(d)
    remember(card)
    change = None
    if old:
        new_report = (old.get('latest_report') or {}).get('accn') != (card['latest_report'] or {}).get('accn')
        if new_report or old['rule'] != card['rule']:
            change = dict(ticker=card['ticker'], new_report=new_report, rule_before=old['rule'],
                          rule_now=card['rule'], report=card['latest_report'])
    return card, change


def index(cards, summary):
    def cell(x):
        return html.escape('-' if x is None else str(x))
    rows = []
    for c in sorted(cards, key=lambda c: (c['rule'], c['ticker'])):
        r = c['latest_report'] or {}
        e = c['earnings_vs_cash'] or {}
        link = f'<a href="{html.escape(r["url"])}">{r["form"]} {r["filed"]}</a>' if r else '-'
        gap = None if not e else f"{e['gap_to_assets']:+.1%}" + (' FLAG' if e.get('flagged') else '')
        name = f"{c['ticker']}_{c['data_date']}"
        rows.append(f"<tr><td><a href='dossier_{name}.html'>{cell(c['ticker'])}</a><td>{cell(c['name'])}"
                    f"<td>{link}<td class='{c['rule']}'>{cell(c['rule'])}<td>{cell(c['altman_z2'])}"
                    f"<td>{cell(c['ohlson_p'])}<td>{cell(c['zmijewski_p'])}<td>{cell(gap)}</tr>")
    page = ("<!doctype html><meta charset=utf-8><title>Issuer cards</title><style>body{font:15px/1.45 system-ui;"
            "margin:2em;color:#183636}table{border-collapse:collapse}td,th{border-bottom:1px solid #ddd;"
            "padding:.35em .7em;text-align:left}.S2{background:#f6c9c4}.S3{background:#fdeab0}</style>"
            f"<h1>Issuer risk cards, data date {summary['data_date']}</h1><p>Built {summary['built']} of "
            f"{summary['total']}. Source: SEC EDGAR. Illustrative rules S1-S4, thresholds not validated. Not investment advice.</p>"
            "<table><tr><th>Ticker<th>Firm<th>Latest report<th>Rule<th>Altman Z''<th>Ohlson p<th>Zmijewski p"
            "<th>Earnings - FCF / assets</tr>" + ''.join(rows) + '</table>')
    (ROOT / 'out' / 'index.html').write_text(page)


def backup():
    """Rotate 14 daily copies of this project's history only."""
    try:
        folder = HISTORY.parent / 'backup'
        folder.mkdir(exist_ok=True)
        target = folder / f'cards-{date.today().toordinal() % 14:02}.sqlite'
        with closing(sqlite3.connect(HISTORY.as_uri() + '?mode=ro', uri=True)) as source, \
                closing(sqlite3.connect(target)) as copy:
            copy.execute('PRAGMA journal_mode=TRUNCATE')
            source.backup(copy)
            return 'ok' if copy.execute('PRAGMA integrity_check').fetchall() == [('ok',)] else 'failed'
    except sqlite3.Error:
        return 'failed'
    except OSError:
        return 'failed'


def daily(refresh=True, cutoff=None, firms=None):
    cutoff = cutoff or today()
    watch = firms or json.loads((ROOT / 'watchlist.json').read_text())   # firms: CIK numbers
    threshold = screen_threshold()
    built, changes, failed = [], [], []
    for cik in watch:
        try:
            card, change = one(cik, cutoff, refresh, threshold)
            built.append(card)
            if change:
                changes.append(change)
        except Exception as error:  # one firm must not stop the others
            failed.append(dict(cik=cik, error=f'{type(error).__name__}: {error}'[:200]))
    rules = {}
    for c in built:
        rules[c['rule']] = rules.get(c['rule'], 0) + 1
    summary = dict(data_date=cutoff, total=len(watch), built=len(built), rules=rules,
                   changed=len(changes), changes=changes, failed=failed, requests=dict(sec.stats))
    summary['backup'] = backup()
    (ROOT / 'out').mkdir(exist_ok=True)
    index(built, summary)
    (ROOT / 'out' / 'daily.json').write_text(json.dumps(summary, indent=1))
    if refresh:
        notify.flush()
    return summary
