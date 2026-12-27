"""Search in the text of annual reports: SEC 10-K -> sections -> numbered paragraphs -> SQLite ->
keyword ranking (BM25, FTS5) -> passage with firm, report, section, paragraph numbers and a link.

The HTML reader and the quoting are in vendor/rag.py.
This is search by words, not by meaning.
"""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
from urllib.parse import quote as url_quote

import app  # noqa: F401
import sec
import rag
import check

ROOT = app.ROOT
INDEX = ROOT / 'data' / 'search.sqlite'
SECTIONS = {   # id: (title, start heading, end heading)
    '1': ('Item 1. Business', r'item\s*1\b', r'item\s*1a\b'),
    '1A': ('Item 1A. Risk Factors', r'item\s*1a\b', r'item\s*(1b|1c|2)\b'),
    '3': ('Item 3. Legal Proceedings', r'item\s*3\b', r'item\s*4\b'),
    '7': ("Item 7. Management's Discussion and Analysis", r'item\s*7\b', r'item\s*(7a|8)\b'),
    '7A': ('Item 7A. Market Risk', r'item\s*7a\b', r'item\s*8\b'),
    '8': ('Item 8. Financial Statements', r'item\s*8\b', r'item\s*9\b'),
}
WORDS = 180


def connect():
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(INDEX)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=TRUNCATE')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS report(url PRIMARY KEY, company, form, filed, missing_sections);
      CREATE TABLE IF NOT EXISTS passage(url, id, section, title, p_from, p_to, text, PRIMARY KEY(url, id));''')
    return db


def paragraphs_to_passages(lines, words=WORDS):
    """[(first paragraph, last paragraph, text)] of about `words` words; a short last paragraph is repeated."""
    out, start, size = [], 0, 0
    for i, line in enumerate(lines):
        size += len(line.split())
        if size >= words or i == len(lines) - 1:
            block = ' '.join(lines[start:i + 1])
            if len(block.split()) > 2 * words:   # one very long paragraph or table
                out += [(start + 1, i + 1, ' '.join(w)) for w in rag.chunk_words(block.split(), words, 30)]
            else:
                out.append((start + 1, i + 1, block))
            overlap = i > start and len(line.split()) < 60 and i != len(lines) - 1
            start = i if overlap else i + 1
            size = len(line.split()) if overlap else 0
    return out


def passages(company, html):
    """(passages of all sections found, names of sections not found)."""
    text = rag.html_to_text(html)
    found, missing = [], []
    for key, (title, start, end) in SECTIONS.items():
        body = rag.extract_section(text, start, end)
        if len(body.split()) < 30:
            missing.append(title)
            continue
        for n, (a, b, chunk) in enumerate(paragraphs_to_passages(body.split('\n')), 1):
            found.append(dict(id=f'{company}-{key}-{n:03d}', section=key, title=title, p_from=a, p_to=b, text=chunk))
    if not found:   # no recognisable headings: search the whole document and say so
        for n, (a, b, chunk) in enumerate(paragraphs_to_passages(text.split('\n')), 1):
            found.append(dict(id=f'{company}-ALL-{n:03d}', section='ALL', title='Whole document', p_from=a, p_to=b, text=chunk))
    return found, missing


def add(db, company, form, filed, url, html=None):
    """Indexes one report once."""
    if db.execute('SELECT 1 FROM report WHERE url=?', (url,)).fetchone():
        return
    if html is None:
        body = sec.get(url)
        if body is None:
            raise RuntimeError('Report missing from cache: ' + url)
        html = body.decode('utf-8', 'replace')
    found, missing = passages(company, html)
    with db:
        db.execute('INSERT INTO report VALUES(?,?,?,?,?)', (url, company, form, filed, json.dumps(missing)))
        db.executemany('INSERT INTO passage VALUES(?,?,?,?,?,?,?)', [
            (url, p['id'], p['section'], p['title'], p['p_from'], p['p_to'], p['text']) for p in found])


def load(db, url):
    meta = db.execute('SELECT * FROM report WHERE url=?', (url,)).fetchone()
    return [dict(row, company=meta['company'], form=meta['form'], filed=meta['filed'])
            for row in db.execute('SELECT * FROM passage WHERE url=? ORDER BY id', (url,))]


def link(url, sentence):
    """Opens the filing at the sentence in browsers that support text fragments."""
    words = sentence.rstrip('.').split()[:6]
    return url + '#:~:text=' + url_quote(' '.join(words), safe='')


FILLER = set('please tell me about explain describe give us our this these those some any might should'.split())
FILLER.update("much many here more most very also if go get make really whether".split())

# Each row links everyday vocabulary with common filing terminology.
GROUPS = """
supplier vendor supply_chain
lawsuit litigation proceedings claims settlement legal_proceedings
debt borrowings indebtedness
sale revenue
employee people workforce personnel workers headcount employed human_capital
salary wage compensation payroll base_pay
retirement pension benefits defined_benefit
training education
sell product service manufacture distribute
biggest largest major significant
client customer
depend reliance concentration
deliver supply shipment disruption
damage harm adverse impact
cyberattack cybersecurity breach cyber incidents
privacy data confidential private_information
cash liquidity cash_flows
generate provided
borrow availability capacity unused credit_facility
credit revolving facility revolver
loan lending advances
bond note debenture
pay repay repayment maturity maturities due long_term_debt
spend spending expenditures capital capital_expenditures
building property facilities plant
equipment machinery
growth increase higher grew
decline decrease lower down
profit earnings net_income
dilution diluted dilutive
currency exchange foreign foreign_exchange
swing fluctuation volatility exposure
hedge derivatives hedging
count recognize recognition
check testing assessment evaluate
lost loss impairment impaired
rent lease rental operating_lease
buy purchase acquisition
buyback repurchase treasury_stock
dividend distribution payout
tax taxation taxes
stock equity common_stock
inventory stockpile inventories finished_goods
cost expense
competition competitors competitive
inflation pricing prices
insurance coverage insured
warranty guarantees
environment emissions pollution
climate weather environmental
regulation compliance regulatory
patent trademark intellectual_property
merger acquisition combination
""".strip().splitlines()


def search(db, url, question, k=3):
    words = [w for w in rag.terms(question) if w not in FILLER]
    if not words or k <= 0:
        return []
    original = set(words)
    extra = set()
    for group in GROUPS:
        terms = group.split()
        if any(w in original or w + 's' in original for w in terms):
            extra.update(w.replace('_', ' ') for w in terms
                         if w not in original and w + 's' not in original)
    chunks = load(db, url)
    scores = {}
    with closing(sqlite3.connect(':memory:')) as idx:
        idx.execute("CREATE VIRTUAL TABLE t USING fts5(body, title, tokenize='porter unicode61')")
        idx.executemany('INSERT INTO t(rowid,body,title) VALUES(?,?,?)',
                        [(i, c['text'], c['title']) for i, c in enumerate(chunks)])
        # Normalize separately so even a rare expansion scores below the best direct match.
        for terms, weight in ((dict.fromkeys(words), 1), (sorted(extra), 0.9)):
            if not terms:
                continue
            query = ' OR '.join(f'"{w}"' for w in terms)
            rows = idx.execute('SELECT rowid, -bm25(t,1,0.12) FROM t WHERE t MATCH ?', (query,)).fetchall()
            peak = max((v for _, v in rows), default=1)
            for i, value in rows:
                scores[i] = scores.get(i, 0) + weight * value / peak
    pairs = set(zip(words, words[1:]))
    for i in scores:
        tokens = rag.terms(chunks[i]['text'])
        if pairs.intersection(zip(tokens, tokens[1:])):
            scores[i] *= 1.25
    order = sorted(scores, key=lambda i: (-scores[i], i))
    hits = [dict(chunks[i], score=round(scores[i], 6)) for i in order[:k]]
    for h in hits:
        h['quote'] = rag.quote(h['text'], question)
        h['link'] = link(url, h['quote'])
        h['place'] = f"{h['company']} {h['form']} filed {h['filed']}, {h['title']}, paragraphs {h['p_from']}-{h['p_to']}"
    return hits


def show(hits):
    if not hits:
        return 'NOT FOUND IN SOURCES'
    return '\n\n'.join(f"[{h['id']}] score {h['score']}\n  {h['place']}\n  \"{h['quote']}\"\n  {h['link']}" for h in hits)


def verify_answer(answer, hits, cutoff):
    """Keeps only sentences that cite a retrieved passage and survive the reused checker (vendor/check.py):
    a quote has to be word for word in that passage, numbers have to stand inside the quote, no advice."""
    index = {h['id']: dict(text=h['text']) for h in hits}
    kept, rejected = [], []
    for item in (answer or {}).get('answer', []):
        why = check.reason(item, index, cutoff)
        if not why and not item.get('quote'):
            why = 'no quote'
        if not why:
            why = '' if item['quote'] in index[item['ids'][0]]['text'] else 'unverified quote'
        (rejected.append(dict(item=item, reason=why)) if why else kept.append(item))
    return kept, rejected


def ask(db, url, company, question, mode, cutoff, k=5):
    """Retrieval, then a model writes the answer from the passages only; code checks it.

    mode 'files': the prompt is written to model_io/ and the answer file is waited for.
    mode 'codex': the Codex CLI of this computer answers (vendor/model.py, read-only sandbox).
    """
    from model import Model
    hits = search(db, url, question, k)
    # one request file per question and passages, so an old answer is never read for a new question
    key = hashlib.sha256(json.dumps([url, question, [h['id'] for h in hits]]).encode()).hexdigest()[:8]
    model = Model(f'{company}-{key}', cutoff, mode)
    name = 'rag_answer'
    data = dict(question=question, passages=[{'id': h['id'], 'place': h['place'], 'text': h['text']} for h in hits])
    answer = model.ask(name, data)
    kept, rejected = verify_answer(answer, hits, cutoff)
    return hits, kept, rejected
