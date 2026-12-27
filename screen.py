"""Rule written down first (rules/screen_rule.json, hash next to it), then checked on history.

  python3 invest.py screen
"""
import csv
import hashlib
import json

import app  # noqa: F401
import sec

ROOT = app.ROOT
MIN_ASSETS = 1e8


def frame(tag, period, offline=False):
    """{cik: (value, name)} for one tag and calendar period; {} when SEC has no such frame."""
    url = f'https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json'
    try:
        data = sec.get(url, offline=offline)
    except RuntimeError as error:
        if ' 404 ' in str(error):
            return {}
        raise
    if data is None:
        raise FileNotFoundError('not in the local cache: ' + url)
    return {r['cik']: (r['val'], r['entityName']) for r in json.loads(data)['data']}


def year(y, offline=False):
    ni = frame('NetIncomeLoss', f'CY{y}', offline)
    ocf = frame('NetCashProvidedByUsedInOperatingActivities', f'CY{y}', offline)
    capex = dict(frame('PaymentsToAcquireProductiveAssets', f'CY{y}', offline))
    capex.update(frame('PaymentsToAcquirePropertyPlantAndEquipment', f'CY{y}', offline))
    assets = frame('Assets', f'CY{y}Q4I', offline)
    excluded = set(frame('Deposits', f'CY{y}Q4I', offline)) | set(frame('PremiumsEarnedNet', f'CY{y}', offline))
    return dict(ni=ni, ocf=ocf, capex=capex, assets=assets, excluded=excluded)


def rows(data):
    """[(cik, name, gap, return on assets)] of the universe of one year."""
    out = []
    for cik, (ni, name) in data['ni'].items():
        if cik in data['excluded'] or any(cik not in data[k] for k in ('ocf', 'capex', 'assets')):
            continue
        assets = data['assets'][cik][0]
        if assets < MIN_ASSETS:
            continue
        free = data['ocf'][cik][0] - data['capex'][cik][0]
        out.append((cik, name, (ni - free) / assets, ni / assets))
    return out


def split(universe):
    """(flagged, rest): the highest fifth of the gap."""
    ordered = sorted(universe, key=lambda r: (-r[2], r[0]))
    n = round(len(ordered) / 5)
    return ordered[:n], ordered[n:]


def fell(group, following):
    """(number that fell, number with a next year)."""
    known = down = 0
    for cik, _, _, roa in group:
        if cik in following['ni'] and cik in following['assets'] and following['assets'][cik][0] > 0:
            known += 1
            down += following['ni'][cik][0] / following['assets'][cik][0] < roa
    return down, known


def profitable(universe):
    return [r for r in universe if r[3] > 0]


def evaluate(years, keep=lambda universe: universe):
    """years: {y: data}. Flags in every year that has a following one; the last year is the current list."""
    history, total = [], [0, 0, 0, 0]
    for y in sorted(years)[:-1]:
        flagged, rest = split(keep(rows(years[y])))
        a, b = fell(flagged, years[y + 1]), fell(rest, years[y + 1])
        total = [t + v for t, v in zip(total, (*a, *b))]
        history.append(dict(year=y, universe=len(flagged) + len(rest), flagged=len(flagged),
                            flagged_fell=a[0] / a[1], rest_fell=b[0] / b[1],
                            flagged_followed=a[1], rest_followed=b[1]))
    last = max(years)
    flagged, rest = split(keep(rows(years[last])))
    return dict(current=dict(year=last, universe=len(flagged) + len(rest), flagged=len(flagged),
                             threshold_gap=flagged[-1][2] if flagged else None,
                             firms=[dict(cik=c, name=n, gap=round(g, 4)) for c, n, g, _ in flagged]),
                history=dict(first=history[0]['year'], last=history[-1]['year'],
                             flagged_fell=total[0] / total[1], rest_fell=total[2] / total[3],
                             flagged_firm_years=total[1], rest_firm_years=total[3],
                             years_where_flagged_fell_more=sum(h['flagged_fell'] > h['rest_fell'] for h in history),
                             years=history))


def check_rule():
    body = (ROOT / 'rules' / 'screen_rule.json').read_bytes()
    stored = (ROOT / 'rules' / 'screen_rule.sha256').read_text().split()[0]
    if hashlib.sha256(body).hexdigest() != stored:
        raise SystemExit('rules/screen_rule.json was changed after it was fixed. Not running.')
    return json.loads(body)


def report(result):
    c, h = result['current'], result['history']
    lines = ['# Earnings far above free cash flow', '',
             f"Year {c['year']}: {c['universe']:,} firms, flagged {c['flagged']:,} (gap at least "
             f"{c['threshold_gap']:.1%} of assets).",
             f"History {h['first']}-{h['last']}: profitability fell in the next year for {h['flagged_fell']:.1%} of flagged "
             f"firm-years ({h['flagged_firm_years']:,}) and {h['rest_fell']:.1%} of the others ({h['rest_firm_years']:,}).",
             f"Flagged fell more often in {h['years_where_flagged_fell_more']} of {len(h['years'])} years.", '',
             'A sign to look closer, not a forecast and not investment advice. Firms that stopped filing are not',
             'followed (survivorship). Frames carry the latest reported value, including later restatements.',
             '', '| Year flagged | Firms | Flagged fell | Others fell |', '|---|---|---|---|']
    lines += [f"| {y['year']} | {y['universe']} | {y['flagged_fell']:.1%} | {y['rest_fell']:.1%} |" for y in h['years']]
    if 'profitable_only' in result:
        c, h = result['profitable_only']['current'], result['profitable_only']['history']
        lines += ['', '## Second reading, added after the first run: profitable firms only', '',
                  f"Year {c['year']}: {c['universe']:,} profitable firms, flagged {c['flagged']:,}. History: profitability fell for "
                  f"{h['flagged_fell']:.1%} of flagged firm-years and {h['rest_fell']:.1%} of the others; flagged fell more "
                  f"often in {h['years_where_flagged_fell_more']} of {len(h['years'])} years. It is not an independent test."]
    return '\n'.join(lines) + '\n'


def run(offline=False):
    rule = check_rule()
    first, last = rule['history_years'][0], rule['current_year']
    years = {y: year(y, offline) for y in range(first, last + 1)}
    result = evaluate(years)
    result['profitable_only'] = evaluate(years, profitable)
    out = ROOT / 'out'
    out.mkdir(exist_ok=True)
    (out / 'screen.json').write_text(json.dumps(result, indent=1))
    (out / 'screen.md').write_text(report(result))
    with open(out / 'screen_flagged.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, ['cik', 'name', 'gap'])
        w.writeheader()
        w.writerows(result['current']['firms'])
    return result
