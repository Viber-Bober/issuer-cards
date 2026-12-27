"""Why does the computed Piotroski score of BBBY (filing date 2023-06-14) differ from the reference by one?

Second, independent implementation straight from the SEC companyfacts file, under both asset conventions.
"""
import json
import sqlite3

import app  # noqa: F401
import sec
import dossier

CIK, CUTOFF, REFERENCE = '0000886158', '2023-06-14', 2
NAMES = ['ROA>0', 'CFO>0', 'ROA up', 'CFO>NI', 'leverage down', 'liquidity up', 'no new shares', 'margin up', 'turnover up']


def series(facts, tag, unit='USD', flow=True):
    """{period end: value}: annual 10-K values first filed on or before the cutoff."""
    out = {}
    rows = facts['facts']['us-gaap'].get(tag, {}).get('units', {}).get(unit, [])
    for x in sorted(rows, key=lambda x: x['filed']):
        if x['filed'] > CUTOFF or x['form'] != '10-K' or ('start' in x) != flow:
            continue
        if flow and not 350 <= (sec_days(x['end']) - sec_days(x['start'])) <= 380:
            continue
        out.setdefault(x['end'], x['val'])
    return out


def sec_days(text):
    from datetime import date
    return date.fromisoformat(text).toordinal()


def score(facts, year_end_assets):
    def first(tags, **kw):
        merged = {}
        for t in tags:
            for k, v in series(facts, t, **kw).items():
                merged.setdefault(k, v)
        return merged
    f = sec.CONFIG['flows']
    ni, cfo = first(f['net_income']), first(f['ocf'])
    sales, gross = first(f['revenue']), first(['GrossProfit'])
    assets = first(['Assets'], flow=False)
    ltd = first(['LongTermDebtNoncurrent', 'LongTermDebt'], flow=False)
    cur_a, cur_l = first(['AssetsCurrent'], flow=False), first(['LiabilitiesCurrent'], flow=False)
    shares = first(['CommonStockSharesOutstanding'], unit='shares', flow=False)
    y0, y1, y2 = sorted(ni, reverse=True)[:3]
    base0, base1 = (assets[y0], assets[y1]) if year_end_assets else (assets[y1], assets[y2])
    return [int(b) for b in (
        ni[y0] / base0 > 0, cfo[y0] > 0, ni[y0] / base0 > ni[y1] / base1, cfo[y0] > ni[y0],
        ltd[y0] / ((assets[y0] + assets[y1]) / 2) < ltd[y1] / ((assets[y1] + assets[y2]) / 2),
        cur_a[y0] / cur_l[y0] > cur_a[y1] / cur_l[y1], shares[y0] <= shares[y1],
        gross[y0] / sales[y0] > gross[y1] / sales[y1], sales[y0] / base0 > sales[y1] / base1)]


def main():
    source, subs = sec.company(CIK)
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    sec.CONFIG.setdefault('BBBY', CIK)
    tool = next(m for m in dossier.build(db, 'BBBY', CUTOFF, source, subs)['models'] if m['name'] == 'Piotroski F')
    start, end = score(source, False), score(source, True)
    lines = [f'Piotroski F, BBBY, data filed up to {CUTOFF}. Reference value (separate script): {REFERENCE}.',
             f"Tool: {tool['value']}. Second implementation, beginning-of-year assets (Piotroski 2000): {sum(start)}; "
             f'year-end assets: {sum(end)}.', '', 'component | beginning assets | year-end assets']
    lines += [f'{n} | {a} | {b}' for n, a, b in zip(NAMES, start, end)]
    differ = [n for n, a, b in zip(NAMES, start, end) if a != b]
    lines += ['', 'Components that change with the convention: ' + (', '.join(differ) or 'none')]
    text = '\n'.join(lines) + '\n'
    (app.ROOT / 'out').mkdir(exist_ok=True)
    (app.ROOT / 'out' / 'piotroski_check.md').write_text(text)
    print(text)
    return tool['value'], sum(start), sum(end)


if __name__ == '__main__':
    main()
