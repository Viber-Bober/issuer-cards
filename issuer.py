"""One issuer: SEC filings -> metrics -> rules -> conclusion card with places in the annual report.

  python3 invest.py card 886158 --date 2022-04-20
"""
import html
import json
import re

import app  # noqa: F401
import sec
import dossier
import rag
import cards
import textsearch

ROOT = app.ROOT
TOPICS = [  # (title, question for the ranking, words one of which the passage must contain)
    ('Going concern', 'substantial doubt about ability to continue as a going concern', r'going concern'),
    ('Liquidity and credit', 'liquidity cash revolving credit facility borrowing capacity', r'revolving|credit facility'),
    ('Debt covenants', 'debt covenants default borrowing restrictions', r'covenants?\b'),
    ('Internal control', 'material weakness in internal control over financial reporting', r'material weakness'),
    ('Suppliers', 'vendors suppliers payment terms merchandise supply', r'\b(vendor|supplier)s?\b'),
]
CHECKED = ('revenue', 'net_income', 'ocf', 'assets', 'liabilities', 'equity', 'cash')


def annual_report(subs, cutoff):
    return next((r for r in cards.reports(subs) if r['form'] == '10-K' and r['filed'] <= cutoff), None)


def places(db, url, company, report):
    """For each topic the best passage that really contains the word, with a quote and its place."""
    textsearch.add(db, company, report['form'], report['filed'], report['url'])
    out = []
    for title, question, needed in TOPICS:
        hits = textsearch.search(db, url, question, k=30)
        hit = next((h for h in hits if re.search(needed, h['text'], re.I)), None)
        if not hit:
            out.append(dict(topic=title, found=False))
            continue
        # The section number can end in a period, leaving the heading on sentence one.
        heading = hit['title'].partition('. ')[2]
        sentences = []
        for sentence in re.split(r'(?<=[.!?])\s+', hit['text']):
            if heading and sentence.lower().startswith(heading.lower() + ' '):
                sentence = sentence[len(heading):].lstrip()
            if re.search(needed, sentence, re.I):
                sentences.append(sentence)
        if not sentences:
            out.append(dict(topic=title, found=False))
            continue
        stems = {w[:5] for w in rag.terms(question)}
        best = max(sentences, key=lambda s: len(stems & {w[:5] for w in rag.terms(s)}))[:300]
        out.append(dict(topic=title, found=True, quote=best, place=hit['place'], id=hit['id'],
                        link=textsearch.link(url, best)))
    return out


def numbers_in_report(d, report_html):
    """Do the card's latest annual figures stand in the text of the annual report itself?

    The figures come from the XBRL data service, the text from the filed document: two different files.
    """
    text = rag.html_to_text(report_html)
    rows = cards.rows_by_period(d)
    end = max((e for e, r in rows.items() if 'revenue' in r and 'assets' in r), default=None)
    out = []
    for name in CHECKED:
        value = rows.get(end, {}).get(name)
        if value is None:
            continue
        forms = {f'{abs(value) / 1e3:,.0f}', f'{abs(value) / 1e6:,.0f}', f'{abs(value) / 1e6:,.1f}', f'{abs(value):,.0f}'}
        found = any(len(f) > 2 and re.search(r'(?<![\d,.])' + re.escape(f) + r'(?![\d]|[,.]\d)', text) for f in forms)
        out.append(dict(name=name, period_end=end, value=value, found=found))
    return out


def build(who, cutoff=None, refresh=False):
    cutoff = cutoff or cards.today()
    cik = cards.to_cik(who)
    source, subs = cards.load(cik, refresh)
    d = cards.build_dossier(cik, cards.derive(source), subs, cutoff)
    card = cards.make_card(d, subs, cutoff, cards.screen_threshold())
    # Only filings up to the date of the card may be shown as "latest".
    card['latest_report'] = next((r for r in cards.reports(subs) if r['filed'] <= cutoff), None)
    card['annual_report'] = report = annual_report(subs, cutoff)
    card['places'], card['numbers_checked'], card['text_note'] = [], [], None
    if report:
        try:
            body = sec.get(report['url'])
            if body is None:
                raise RuntimeError('Report missing from cache.')
            document = body.decode('utf-8', 'replace')
            db = textsearch.connect()
            card['places'] = places(db, report['url'], card['ticker'], report)
            db.close()
            card['numbers_checked'] = numbers_in_report(d, document)
        except RuntimeError as error:
            card['text_note'] = str(error)
    else:
        card['text_note'] = 'No 10-K filed up to this date.'
    out = ROOT / 'out'
    out.mkdir(exist_ok=True)
    dossier.save(d)
    stem = out / f"issuer_{card['ticker']}_{cutoff}"
    text = markdown(card)
    stem.with_suffix('.md').write_text(text)
    stem.with_suffix('.html').write_text(page(card))
    stem.with_suffix('.json').write_text(json.dumps(card, indent=1))
    return card, stem.with_suffix('.html')


def markdown(c):
    r = c['annual_report']
    lines = [f"# {c['name']} ({c['ticker']}), data up to {c['data_date']}", '',
             f"**Result by rules:** {c['result']}", '']
    if c['latest_report']:
        x = c['latest_report']
        lines.append(f"Latest report: {x['form']} filed {x['filed']} (period end {x['period_end']}) {x['url']}")
    if r:
        lines.append(f"Annual report: 10-K filed {r['filed']} (period end {r['period_end']}) {r['url']}")
    lines += ['', '## Indicators (computed by code)', '', '| Indicator | Value | Period or reason |', '|---|---|---|']
    lines += [f"| {k} | {v['value'] or '-'} | {v['note']} |" for k, v in c['indicators'].items()]
    e = c['earnings_vs_cash']
    lines += ['', '## Earnings against cash', '']
    if e:
        lines.append(f"Year to {e['period_end']}: net income {e['net_income'] / 1e6:,.0f} million, free cash flow "
                     f"{e['free_cash_flow'] / 1e6:,.0f} million, gap {e['gap_to_assets']:+.1%} of assets.")
        if e['flagged'] is not None:
            lines.append(f"Flag limit (highest fifth of US firms in the screen): {e['threshold']:+.1%}. "
                         + ('FLAGGED: look closer at the quality of earnings.' if e['flagged'] else 'Not flagged.'))
    else:
        lines.append('Not computed: the four numbers are not all reported.')
    lines += ['', '## Places in the annual report (word search; a mention is not a finding)', '']
    for p in c['places']:
        if p['found']:
            lines += [f"**{p['topic']}** - {p['place']}", f"> {p['quote']}", p['link'], '']
        else:
            lines += [f"**{p['topic']}** - no passage with the word in the searched sections.", '']
    if c['text_note']:
        lines.append('Text not searched: ' + c['text_note'])
    if c['numbers_checked']:
        ok = sum(n['found'] for n in c['numbers_checked'])
        lines += ['', f"## Check of figures", '', f"{ok} of {len(c['numbers_checked'])} latest annual figures stand in "
                  'the text of the annual report itself (' + ', '.join(
                      f"{n['name']}{'' if n['found'] else ' NOT FOUND'}" for n in c['numbers_checked']) + ').']
    lines += ['', 'Illustrative rules S1-S4, thresholds not validated. Not checked: news, share prices, payment history, courts.',
              'Not investment advice.']
    return '\n'.join(lines) + '\n'


def page(c):
    """The same card as a small HTML page."""
    out = ['<!doctype html><meta charset=utf-8><title>Issuer card</title><style>body{font:16px/1.5 system-ui;'
           'max-width:900px;margin:auto;padding:1.5em;color:#183636}td,th{border-bottom:1px solid #ddd;padding:.3em .6em;'
           'text-align:left}blockquote{border-left:3px solid teal;margin:.3em 0;padding-left:.8em}a{word-break:break-all}</style>']
    table = False
    for line in markdown(c).split('\n'):
        t = html.escape(line)
        t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
        t = re.sub(r'(https://[^\s<]+)', lambda m: f'<a href="{m[1]}">{"open the place" if "#:~:" in m[1] else m[1]}</a>', t)
        if line.startswith('|'):
            if set(line) <= set('|- '):
                continue
            if not table:
                out.append('<table>')
                table = True
            out.append('<tr><td>' + '<td>'.join(x.strip() for x in t.strip('|').split('|')) + '</tr>')
            continue
        if table:
            out.append('</table>')
            table = False
        if line.startswith('## '):
            out.append(f'<h2>{t[3:]}</h2>')
        elif line.startswith('# '):
            out.append(f'<h1>{t[2:]}</h1>')
        elif line.startswith('> '):
            out.append(f'<blockquote>{t[5:]}</blockquote>')
        elif line:
            out.append(f'<p>{t}</p>')
    return '\n'.join(out) + '\n'
