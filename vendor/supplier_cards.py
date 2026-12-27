"""Risk card for an SEC filer. Code applies the illustrative rules S1-S4; nothing here approves a company."""
from datetime import date, timedelta

def money(v):
    return f'USD {v / 1e6:,.0f} million'

# One research source per indicator, each opened and read on 2026-12-27. "Content not checked" = only the reference itself was confirmed.
REFS = {
    "Altman Z''": "Altman, Iwanicz-Drozdowska, Laitinen, Suvas (2017), J. of Int. Financial Management & Accounting 28(2). Abstract: the general Z-Score model reaches about 0.75 accuracy in most countries, above 0.90 with country-specific re-estimation. Z'' variant and the 1.1 / 2.6 thresholds: not checked. https://international.vlex.com/vid/financial-distress-prediction-in-855618057",
    'Ohlson O': 'Ohlson (1980), J. of Accounting Research 18(1):109-131. Abstract (cut off on the page): conditional logit model of bankruptcy, data 1970-1976. Accuracy: not checked. https://scispace.com/papers/financial-ratios-and-the-probabilistic-prediction-of-2j7sbz5kua',
    'Zmijewski X': 'Zmijewski (1984), J. of Accounting Research 22:59-82. Content not checked, only the reference. https://synapsesocial.com/papers/W2006680549',
    'Beneish M': 'Beneish (1999), Financial Analysts Journal 55(5):24-36. Abstract: the model identifies about half of manipulators before public discovery; a screen, not proof. https://ideas.repec.org/a/taf/ufajxx/v55y1999i5p24-36.html',
    'Piotroski F': 'Piotroski (2000), J. of Accounting Research 38 (Supplement). Text: among high book-to-market firms, picking financially strong ones raised mean annual returns by at least 7.5% (1976-1996). About stock returns, not company default. https://test2.ivey.uwo.ca/media/3775523/value_investing_the_use_of_historical_financial_statement_information.pdf',
    'DuPont': 'Soliman (2008), The Accounting Review 83(3):823-853. Abstract: DuPont components add information about future earnings changes (on return on net operating assets, not ROE as here). https://www.sciencegate.app/document/10.2308/accr.2008.83.3.823',
    'Accruals': 'Sloan (1996), The Accounting Review 71(3):289-315. Abstract: earnings persistence depends on the accrual and cash flow parts. Not a default test. https://www.cuhk.edu.hk/acy2/workshop/June2009Wasley/1996TAR).pdf',
    'Operating cash flow': 'Gentry, Newbold, Whitford (1984), Univ. of Illinois BEBR working paper 1023. Against: cash flow from operations components were not significant in predicting failure (33+33 firms, no hold-out). https://www.ideals.illinois.edu/items/29026/bitstreams/97187/data.pdf',
    'CUSUM': 'Page (1954), Biometrika 41:100-115. General change detection method, not a study of firms; content not checked. https://scilit.com/publications/d0055158852ec43caf186df91923e688',
}

NO_REF = 'no verified research source'

NAMES = ["Altman Z''", 'Ohlson O', 'Zmijewski X', 'Beneish M', 'Piotroski F', 'DuPont', 'Accruals', 'Cash runway', 'CUSUM',
         'Equity', 'Operating cash flow', 'Share buybacks', 'Insolvency-type 8-K filings']

def firm_values(d):
    """{indicator: (value text or None, period end or reason)} from a dossier dict."""
    out = {n: (None, 'not computed') for n in NAMES}
    for m in d['models']:
        text = f"{m['value']:.2f}" + (f", p = {m['p']:.2f}" if 'p' in m else '') if 'value' in m else None
        limited = f"; limited: {', '.join(m['reasons'])}" if m.get('sufficiency') == 'limited' else ''
        out[m['name']] = (text, m['end'] + limited if text else m['status'])
    for s in d['signals']:
        name = {'z': "Altman Z''", 'equity': 'Equity', 'ocf': 'Operating cash flow', 'buybacks': 'Share buybacks'}[s['signal']]
        if 'value' in s:
            out[name] = (f"{s['value']:.2f}" if s['signal'] == 'z' else money(s['value']),
                         s['end'] + ('; liabilities calculated, not reported' if s.get('calculated') else ''))
    since = str(date.fromisoformat(d['cutoff']) - timedelta(days=365))
    hits = [e for e in d['events'] if set(e['items']) & {'1.03', '2.04', '4.02'} and e['filed'] >= since]
    out['Insolvency-type 8-K filings'] = (str(len(hits)), 'year to ' + d['cutoff'])
    return out

def firm_result(d):
    """(indicator values, result text, flags, equity) of a real SEC filer.Card for a real SEC filer. If none of the three failure formulas is computed, rules S3/S4 are not applied."""
    v = firm_values(d)
    models = {m['name']: m for m in d['models']}
    stop = v['Insolvency-type 8-K filings'][0] != '0'
    equity = next((s['value'] for s in d['signals'] if s['signal'] == 'equity' and 'value' in s), None)
    have = [n for n in ("Altman Z''", 'Ohlson O', 'Zmijewski X') if v[n][0] is not None]
    flags = [n for n in have if (float(v[n][0]) < 1.1 if n == "Altman Z''" else models[n]['p'] >= .5)]
    if stop:
        result = 'S2: stop. Open that 8-K filing before anything else.'
    elif flags or equity is not None and equity < 0:
        result = 'S3: risk flag present (' + ', '.join(flags or ['equity below zero']) + '). Needs a closer look.'
    elif not have:
        result = "NOT DECIDED: none of Z'', Ohlson, Zmijewski could be computed. Needs a closer look."
    else:
        result = f'S4: no flags found ({len(have)} of 3 failure formulas computed: {", ".join(have)}).'
    return v, result, flags, equity

def liability_notes(d):
    """One line per period where a formula used calculated liabilities."""
    used = {x['end'] for x in d['models'] if x.get('calculated') and 'value' in x}
    used |= {s['end'] for s in d['signals'] if s.get('calculated') and s['signal'] == 'z'}
    return [f"Total liabilities {m['end']}: {money(m['value'])}, CALCULATED as Assets - total equity "
            '(incl. noncontrolling interest); no Liabilities tag in XBRL.'
            for m in d.get('metrics', []) if m['name'] == 'liabilities' and m.get('calculated') and m['end'] in used]

def firm_card(d, name):
    v, result, flags, equity = firm_result(d)
    lines = [f'ISSUER RISK CARD: {name}', f"Data date: {d['cutoff']}. Source: SEC EDGAR. Illustrative rules, not an approval.",
             '', f'RESULT BY RULES (computed by code): {result}', '']
    notes = liability_notes(d)
    lines += notes + [''] if notes else []
    for n in NAMES:
        value, note = v[n]
        lines.append(f'{n}: {value} (period {note})' if value is not None else f'{n}: {note}')
        lines.append('  Research: ' + REFS.get(n, NO_REF))
    lines += ['', 'Signal thresholds are not validated. Numbers were not checked by a person against the filing pages.']
    return '\n'.join(lines) + '\n'
