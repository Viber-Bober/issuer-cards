"""Measures the search on real annual reports. Questions and patterns are fixed beforehand (hash).

  python3 invest.py eval
"""
import hashlib
import json
import re

import app  # noqa: F401
import textsearch

ROOT = app.ROOT


def reports(dataset='golden'):
    filename = 'rag_docs.json' if dataset == 'golden' else f'{dataset}_docs.json'
    return {d['company']: d for d in json.loads((ROOT / 'rules' / filename).read_text())}


def golden(dataset='golden'):
    if dataset not in ('golden', 'holdout', 'holdout2'):
        raise ValueError('unknown set')
    body = (ROOT / 'rules' / f'{dataset}.json').read_bytes()
    stored = ROOT / 'rules' / f'{dataset}.sha256'
    if hashlib.sha256(body).hexdigest() != stored.read_text().split()[0]:
        raise SystemExit(f'rules/{dataset}.json was changed after it was fixed. Not running.')
    return json.loads(body)


def intact(db, gold, missing=(), dataset='golden'):
    """Which questions have a matching sentence at all (does not look at the search)."""
    out = {}
    for ticker in (t for t in gold['reports'] if t not in missing):
        url = reports(dataset)[ticker]['url']
        chunks = textsearch.load(db, url)
        for q in gold['questions']:
            out[ticker, q['id']] = [c['id'] for c in chunks if re.search(q['gold'], c['text'], re.I)]
    return out


def prepare(db, dataset='golden'):
    """Indexes the reports that can be had; returns {ticker: reason} for the others."""
    missing = {}
    for d in reports(dataset).values():
        try:
            textsearch.add(db, d['company'], '10-K', d['filed'], d['url'])
        except RuntimeError as error:
            missing[d['company']] = str(error)
    return missing


def evaluate(db, gold, missing=(), dataset='golden'):
    rows = []
    right = intact(db, gold, missing, dataset)
    for ticker in (t for t in gold['reports'] if t not in missing):
        url = reports(dataset)[ticker]['url']
        total = len(textsearch.load(db, url))
        for q in gold['questions']:
            good = right[ticker, q['id']]
            found = textsearch.search(db, url, q['question'], k=5)
            rank = next((n for n, h in enumerate(found, 1) if h['id'] in good), None)
            rows.append(dict(company=ticker, id=q['id'], question=q['question'], passages=total,
                             matching=len(good), rank=rank, top=found[0]['id'] if found else None))
    usable = [r for r in rows if r['matching']]
    n = len(usable)

    def chance(k):   # probability that k passages drawn at random contain a matching one
        out = 0.0
        for r in usable:
            miss = 1.0
            for i in range(min(k, r['passages'])):
                miss *= (r['passages'] - r['matching'] - i) / (r['passages'] - i)
            out += 1 - max(miss, 0)
        return out / n if n else 0
    return dict(questions=len(rows), with_a_right_place=n,
                hit_at_1=sum(r['rank'] == 1 for r in usable),
                hit_at_5=sum(r['rank'] is not None for r in usable),
                random_hit_at_1=round(chance(1), 2), random_hit_at_5=round(chance(5), 2), rows=rows)


def run(dataset='golden'):
    gold = golden(dataset)
    stem = 'rag_eval' if dataset == 'golden' else f'rag_eval_{dataset}'
    db = textsearch.connect()
    missing = prepare(db, dataset)
    result = evaluate(db, gold, missing, dataset)
    result['not_measured'] = missing
    db.close()
    done = [d for t, d in reports(dataset).items() if t not in missing]
    lines = [f'# Search measurement on {len(done)} real 10-K report(s)', '',
             'Reports: ' + '; '.join(f"{d['name']} 10-K filed {d['filed']} {d['url']}" for d in done),
             *[f'NOT measured: {t} ({why})' for t, why in missing.items()],
             f'Questions and right-answer patterns were fixed before the first search (rules/{dataset}.sha256).',
             'A right place = a passage with a sentence matching the pattern. This is a rough automatic check,',
             'not a person reading the answers.', '',
             f"Questions with a right place in the report: {result['with_a_right_place']} of {result['questions']}.",
             f"Right place first (hit@1): {result['hit_at_1']} of {result['with_a_right_place']} "
             f"(random choice would give about {result['random_hit_at_1']:.0%}).",
             f"Right place in the first five (hit@5): {result['hit_at_5']} of {result['with_a_right_place']} "
             f"(random: about {result['random_hit_at_5']:.0%}).", '',
             '| Firm | Question | Right passages | Rank of first right one |', '|---|---|---|---|']
    lines += [f"| {r['company']} | {r['question']} | {r['matching']} | {r['rank'] or '-'} |" for r in result['rows']]
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out' / f'{stem}.md').write_text('\n'.join(lines) + '\n')
    (ROOT / 'out' / f'{stem}.json').write_text(json.dumps(result, indent=1))
    return result
