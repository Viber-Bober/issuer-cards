"""Current SEC filing summaries and extractive answers."""
from contextlib import closing
from datetime import date, timedelta
import sys

import cards
import issuer
import textsearch

QUESTIONS = {
    'Liquidity and credit': 'What does the company say about access to credit?',
    'Debt covenants': 'What does it say about conditions on its loans?',
    'Suppliers': 'What does it say about suppliers?',
}
EXPLANATIONS = {
    "Altman Z''": "Below 1.1. The mix of earnings, available funds and debt suggests financial strain.",
    'Ohlson O': 'Score p reached 0.5. This combination of debt, losses and cash flow warrants a closer look.',
    'Zmijewski X': 'Score p reached 0.5. Check profits and whether available assets can cover bills.',
}


def alerts(card):
    if card['insolvency_filings_1y']:
        print('8-K alert in the past year: check for bankruptcy, early debt repayment or unreliable accounts.')
    for flag in card['flags']:
        print(flag, EXPLANATIONS[flag])
    if card['equity_usd'] is not None and card['equity_usd'] < 0:
        print('Negative equity: the owners’ recorded stake is below zero.')
    if card['rule'] == 'S4':
        print('No rule fired. Missing figures can still hide risks.')
    if card['rule'] == 'NOT DECIDED':
        print('Too few figures to run any of the three financial strain checks.')


def answers(card):
    report = card['annual_report']
    found = {}
    if report:
        print('Latest 10-K', report['filed'], report['url'])
        try:
            with closing(textsearch.connect()) as db:
                rows = issuer.places(db, report['url'], card['ticker'], report)
                found = {row['topic']: row for row in rows if row['found']}
        except (RuntimeError, OSError) as exc:
            print('Report unavailable:', exc)
    else:
        print('No 10-K found.')
    for topic, question in QUESTIONS.items():
        print(question)
        row = found.get(topic)
        if row:
            print(f'"{row["quote"]}"\n{row["place"]}\n{row["link"]}')
        else:
            print('NOT FOUND IN SOURCES')


def run(firms, analyze, offline):
    today = date.fromisoformat(cards.today())
    start = (today - timedelta(days=13)).isoformat()
    end = today.isoformat()
    failed = False
    for firm in firms:
        print(f'\n{firm.upper()} as of {end}')
        try:
            cik = cards.to_cik(firm)
            source, subs = cards.load(cik, refresh=not offline)
            if not analyze:
                print(f'SEC filings {start} through {end}')
                recent = [r for r in cards.reports(subs, ('8-K', '10-Q', '10-K')) if start <= r['filed'] <= end]
                for r in recent:
                    print(r['filed'], r['form'], r['url'])
                if not recent:
                    print('No filings in this window.')
            d = cards.build_dossier(cik, cards.derive(source), subs, end, context=False)
            d['derived_inputs'] = cards.derived_inputs(d, source)
            card = cards.make_card(d, subs, end)
            if analyze:
                print(cards.card_text(d, card))
            else:
                print(card['result'])
                for key in ("Altman Z''", 'Ohlson O', 'Zmijewski X', 'Equity', 'Operating cash flow'):
                    item = card['indicators'][key]
                    print(key, item['value'] or '-', item['note'])
            alerts(card)
            if analyze:
                answers(card)
        except (KeyError, ValueError, RuntimeError, OSError) as exc:
            print(f'{firm}: {exc}', file=sys.stderr)
            failed = True
    print('Not investment advice.')
    if failed:
        raise SystemExit(1)
