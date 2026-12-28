"""Telegram assistant for the owner: short answers, a few allowed actions, the daily summary with a picture.

Answers one chat only: the chat id in the settings file. The advice word is set by code:
watch, check or nothing (the program writes these words in Russian). The model (Codex CLI of this computer)
only picks one action from a fixed list and answers questions with quotes; without it +TICKER, -TICKER,
plain tickers and the commands портфель (portfolio) and сводка (summary) work. A change of the list is made only
after «да» (yes).
"""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import app
import cards
import hypotheses
import issuer
import market
import notify
import sec
import summary
import textsearch
from company import FORMULAS, SHOWN, advice, cause, firm, label, move_words, plain, profile, short_date

ROOT = app.ROOT
PORTFOLIO = ('DTM', 'RPM', 'FICO', 'MSM', 'SCCO')   # the starting virtual list, not anyone's holdings
END = 'Не инвестиционный совет.'
ACTIONS = ('add', 'remove', 'portfolio', 'card', 'hypothesis', 'summary', 'question', 'none')
# words of a Russian question -> the English question put to the report search
TOPICS = (
    (r'долг|кредит|за[йе]м|ликвидн|деньг', 'What does the company say about access to credit and liquidity?'),
    (r'услови|ковенант', 'What does it say about conditions on its loans?'),
    (r'поставщик|закуп', 'What does it say about suppliers?'),
    (r'клиент|покупател|заказчик', 'What does it say about customers?'),
    (r'риск|опасн|угроз', 'What are the main risks to the business?'),
    (r'суд|иск', 'What legal proceedings are pending?'),
    (r'выручк|продаж|прибыл|убыт', 'Why did revenue and net income change?'),
    (r'дивиденд|выкуп', 'What does it say about dividends and share repurchases?'),
    (r'чем занимает|бизнес|что делает|что за компан', 'What is the business of the company?'),
)
DEFAULT_TOPICS = ('What is the business of the company?', 'What are the main risks to the business?',
                  'What does the company say about access to credit and liquidity?')
ADVICE_WORDS = re.compile(r'\b(купи(те)?|покупай\w*|продавай\w*|продай(те)?|держи(те)?)\b|'
                          r'стоит (купить|продать|покупать|продавать|держать)|рекоменду|целев\w+ цен|цен[аыуе] акци', re.I)
HELP = ('Пиши обычными словами или коротко:\n'
        '+AAPL или -AAPL - добавить или убрать (виртуальный портфель)\n'
        'портфель, сводка, гипотезы\n'
        'DTM - разбор в 3 строки; подробнее - все цифры и ссылки\n'
        'Совет только: следить / проверить / ничего. Не инвестиционный совет.')
TRADE_WORDS = re.compile(r'\b(купить|купи|продать|продай|покупать|продавать|держать|вложить\w*|инвестировать)\b', re.I)


class ModelDown(RuntimeError):
    pass


def money(indicator):
    if indicator['value'] is None:
        return 'нет данных'
    value = re.sub(r'^USD (.*) million$', r'\1 млн $', indicator['value']).replace(',', ' ')
    return value + f" (на {indicator['note'][:10]})"


def score(card, name):
    """The figure exactly as the card computed it: 'p 0.05' for the two probability formulas."""
    item = card['indicators'][name]
    if item['value'] is None:
        return 'не посчитано'
    value = 'p ' + item['value'].split('p = ')[1] if 'p = ' in item['value'] else item['value']
    return value + (', с оговоркой (приближенно)' if 'limited' in item['note'] else '')


def named(url, name):
    """A short name that opens the address; notify makes it clickable."""
    return f"[{name}]({url.replace('(', '%28').replace(')', '%29')})"


def filing(doc):
    """A link with the Russian text 'отчет 8-K от 15.12' (report 8-K of 15.12); the form is 8-K when the codes
    are item numbers."""
    form = next((c for c in doc['codes'] if c.startswith(('10-', 'NT ', '8-K'))), '8-K')
    return named(doc['link'], f"отчет {form} от {short_date(doc['day'])}")


def card_message(f):
    card = f['card']
    word, why = advice(card, f['events'], f.get('history'), price_view(f)[0])   # the word of the short card
    lines = [f"{f['ticker']} - {card['name'].rstrip('.')}. Отчеты SEC на {card['data_date']}.",
             f'Совет: {word}', f'Почему: {why}', '', 'Три формулы финансовых трудностей:',
             f"- Altman Z'': {score(card, FORMULAS[0])}; тревога ниже 1.1",
             f"- Ohlson O: {score(card, 'Ohlson O')}; тревога от 0.50",
             f"- Zmijewski X: {score(card, 'Zmijewski X')}; тревога от 0.50",
             f"Капитал: {money(card['indicators']['Equity'])}; тревога, если меньше нуля",
             f"Деньги от основной работы: {money(card['indicators']['Operating cash flow'])}", '',
             'Подано за 14 дней:']
    computed = [card['indicators'][n]['value'] for n in FORMULAS if card['indicators'][n]['value'] is not None]
    if card['flags'] and len(card['flags']) < len(computed):
        lines.insert(-2, 'Формулы расходятся: часть дает тревогу, часть нет. Это повод открыть отчет, а не вывод.')
    lines += [f"- {r['filed']} {named(r['url'], r['form'] + ' на сайте SEC')}" for r in f['filings']] or ['- ничего']
    for h in f['events']:
        lines.append(f"Гипотеза ({h['advice']}): {h['statement']}. Срок {h['deadline']}. Опровергнуто, если: {h['refuted_if']}")
    if f['d'].get('warning'):
        lines.insert(1, 'Внимание: банк или финансовая компания, формулы ниже к ней не подходят. Совет по ним не используй.')
    if card['latest_report']:
        r = card['latest_report']
        lines += ['', f"Последний отчет: {named(r['url'], r['form'] + ' от ' + r['filed'])}"]
    lines += ['Сигнал формулы не доказывает, что компания перестанет платить. Пороги не проверены на исходах.', END]
    return '\n'.join(lines)


def portfolio():
    path = ROOT / 'data' / 'portfolio.json'
    return json.loads(path.read_text()) if path.exists() else list(PORTFOLIO)


def keep(tickers):
    path = ROOT / 'data' / 'portfolio.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(tickers))


def refusal(ticker, add):
    """Why the list must not change, in one line; '' when it may."""
    held = portfolio()
    if add and ticker not in held and ticker not in cards.tickers():
        return f'SEC не знает тикера {ticker}, не добавил.'
    if add == (ticker in held):
        return f'{ticker} уже в портфеле.' if add else f'{ticker} нет в портфеле.'
    if add and len(held) >= 12:
        return 'В портфеле уже 12 компаний. Сначала убери одну: -ТИКЕР.'
    return ''


def change_portfolio(ticker, add):
    why_not = refusal(ticker, add)
    if why_not:
        return why_not
    held = portfolio()
    keep(held + [ticker] if add else [t for t in held if t != ticker])
    return f"{'Добавил' if add else 'Убрал'} {label(ticker)}. В портфеле: {', '.join(portfolio()) or 'пусто'}."


def propose(changes, state):
    """The chat asks first. changes: [(ticker, add)]."""
    lines, waiting = [], []
    for ticker, add in changes:
        why_not = refusal(ticker, add)
        if why_not:
            lines.append(why_not)
        else:
            waiting.append((ticker, add))
    if waiting:
        state['pending'] = waiting
        ask = ', '.join(f"{'добавить' if add else 'убрать'} {label(ticker)}" for ticker, add in waiting)
        lines.append(f'{ask[0].upper()}{ask[1:]}? Напиши «да».')
    return '\n'.join(lines)


def yearly(what, x):
    if x is None:
        return f'{what}: нет данных'
    return f"{what} {'выросли' if x >= 0 else 'упали'} на {abs(x) * 100:.0f}%"


def price_view(f):
    """(sharp move or None, line about the price, what was filed during a sharp move) from the owner's
    price key; (None, '', '') without it."""
    key = market.price_key()
    if not key:
        return None, '', ''
    today = date.fromisoformat(cards.today())
    try:
        view = summary.quotes(f['ticker'], key, today, summary.bench_prices(key, today))[0]
    except (RuntimeError, ValueError, KeyError, OSError):
        return None, 'Цену акции сейчас получить не удалось.', ''
    move = view['big'] or view['month']
    if not move:
        return None, '', ''
    words = move_words(move)
    words = f'{words[0].upper()}{words[1:]}.'
    return view['big'], words, cause(f.get('filed', []), view['big']['since']) if view['big'] else ''


def short_card(f):
    """A few short lines for the chat: who and the word; why, with the filing it rests on; the price; the
    year in words; what else is new. Nothing is said twice and a filing is a name, not a long address."""
    big, price, during = price_view(f)
    word, why = advice(f['card'], f['events'], f.get('history'), big)
    name, business = profile(f['ticker'], f['card'].get('name'), f['card'].get('sic'))
    dated, told, news = re.match(r'\d\d\.\d\d ', why), None, None
    for doc in f.get('docs', []):
        what = plain(doc)
        if not what:
            continue
        if dated and why.startswith(short_date(doc['day'])) and what[0] in why:
            told = told or doc                          # the reason already says it
        else:
            news = news or (doc, what)
        if news and (told or not dated):
            break
    lines = [f"{name} ({f['ticker']}), {business}: {SHOWN[word]}."]
    if big and why == move_words(big):                  # the price is the reason
        lines.append(f'Почему: {price[0].lower()}{price[1:]} {summary.fresh_cause(why, during)}')
    else:
        lines.append(f'Почему: {why}.' + (f' {filing(told)}' if told else ''))
        if price:
            lines.append(f'{price} {summary.fresh_cause(why, during)}'.strip())
    lines.append(f"За год {yearly('продажи', f['revenue'])}, {yearly('деньги от самой работы', f['cash'])}.")
    if f['card'].get('sic') and 6000 <= int(f['card']['sic']) <= 6999:
        lines.append('Это банк или финансовая компания: расчеты риска к ней не подходят.')
    report = f['card'].get('latest_report')
    if news:
        lines.append(f"Новое: {short_date(news[0]['day'])} {news[1][0]}. {filing(news[0])}")
    elif report and not told:
        lines.append('Последний отчет: ' + named(report['url'], f"{report['form']} от {short_date(report['filed'])}"))
    return '\n'.join(lines + ['Все цифры и расчеты: напиши «подробнее».'])


def watch(held):
    """Watch run for the list: new hypotheses go to the journal; urgent events of these companies are
    sent once by notify. The full report is kept on disk. Returns lines for the summary."""
    report = io.StringIO()
    try:
        with contextlib.redirect_stdout(report):
            failed = hypotheses.run(held, urgent=('SEC',))
    except Exception as error:                            # the summary must still come
        return [f'Проверка событий не прошла ({type(error).__name__}): это не значит, что новостей нет.']
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out' / 'watch.txt').write_text(report.getvalue(), encoding='utf-8')
    return ['Часть источников не прочиталась: это не значит, что там все спокойно.'] if failed else []


def daily_summary(out=None):
    """The one daily chain, the same for `invest.py day`, the bot and «сводка» (summary):
    cards -> watch and hypotheses -> short text -> data/copilot/portfolio.md -> picture.
    Returns (text, picture or None)."""
    held = portfolio()
    if not held:
        return 'Портфель пуст. Добавь компанию: +AAPL', None
    data = summary.collect(held, get=firm)
    notes = watch(held)
    new = summary.happened(data, summary.since(data))
    text = summary.text(data, new, notes)
    summary.copilot_file(data, new, out or os.environ.get('COPILOT_OUT'))
    picture = summary.render(data)
    if not picture:
        text += '\nКартинка не построена: не найден Google Chrome.'
    return text, picture


def copilot(out=None):
    """Only the file for the assistant; the summary state is left as it is."""
    data = summary.collect(portfolio(), get=firm)
    new = summary.happened(data, summary.since(data, keep=False))
    return summary.copilot_file(data, new, out or os.environ.get('COPILOT_OUT'))


def add_hypothesis(ticker, statement, days, refuted_if):
    today = date.fromisoformat(cards.today())
    mark = hashlib.sha256(f'{ticker}|{statement}|{today}'.encode()).hexdigest()[:8]
    link = f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={int(cards.to_cik(ticker))}'
    h = dict(event='hypothesis', id='H-' + mark, source='чат', who=ticker, title='из чата',
             statement=f'{ticker}: {statement}', link=link, published=today.isoformat(),
             deadline=(today + timedelta(days=days)).isoformat(), refuted_if=refuted_if,
             advice='следить', urgent=False, author='owner', created=today.isoformat())
    hypotheses.write_once(h)
    return f"Записал {h['id']}: {h['statement']}\nСрок {h['deadline']}. Опровергнуто, если: {refuted_if}"


def hypothesis_lines():
    known, _ = hypotheses.read_journal()
    if not known:
        return 'Гипотез пока нет. Напиши, например: поставь гипотезу по DTM ...'
    rows = sorted(known.values(), key=lambda h: h['deadline'])
    lines = [f"до {short_date(h['deadline'])} {h['statement']}"[:160] for h in rows[:5]]
    more = f'\nЕще {len(rows) - 5}, все: напиши «подробнее».' if len(rows) > 5 else ''
    return '\n'.join(lines) + more


def codex(prompt, timeout=180):
    """One read-only Codex CLI run in an empty folder. Any problem is ModelDown with a plain reason."""
    import invest
    exe = shutil.which('codex') or shutil.which('codex', path=invest.CODEX_IN_APP)
    if not exe:
        raise ModelDown('Codex на этом компьютере не найден')
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / 'answer.json'
        try:
            done = subprocess.run([exe, 'exec', '--sandbox', 'read-only', '--skip-git-repo-check',
                                   '--output-last-message', str(out), '-'], input=prompt, text=True,
                                  capture_output=True, timeout=timeout, cwd=folder)
        except (subprocess.TimeoutExpired, OSError) as error:
            raise ModelDown('Codex не ответил: ' + type(error).__name__) from None
        if done.returncode or not out.exists():
            raise ModelDown('Codex вернул ошибку (частые причины: исчерпан лимит или не выполнен вход)')
        text = re.sub(r'^```(?:json)?|```$', '', out.read_text().strip()).strip()
    try:
        return json.loads(text)
    except ValueError:
        raise ModelDown('Codex ответил не в нужном формате') from None


def passages(f, question):
    """The program's own card plus up to six paragraphs of the latest annual report."""
    card = f['card']
    text = [card['result']] + [f"{n}: {card['indicators'][n]['value']} (period {card['indicators'][n]['note']})"
                               for n in (*FORMULAS, 'Equity', 'Operating cash flow', 'Share buybacks')]
    found = [dict(id='CARD', place='расчет программы по цифрам SEC', text='\n'.join(text), link='')]
    report = issuer.annual_report(f['subs'], cards.today())
    if report:
        asked = [q for pattern, q in TOPICS if re.search(pattern, question, re.I)]
        english = ' '.join(re.findall(r'[A-Za-z]{3,}', question.replace(f['ticker'], '')))
        asked = ([english] if english else []) + asked or list(DEFAULT_TOPICS)
        with closing(textsearch.connect()) as db:
            textsearch.add(db, f['ticker'], report['form'], report['filed'], report['url'])
            seen = set()
            for q in asked[:3]:
                for h in textsearch.search(db, report['url'], q, k=6 // len(asked[:3])):
                    if h['id'] not in seen:
                        seen.add(h['id'])
                        found.append(dict(id=h['id'], place=h['place'], text=h['text'][:1500], link=h['link']))
    return found


def checked(answer, found):
    """Sentences that survive the repository's quote checker, plus: every year must stand in the quote."""
    items = answer.get('answer') if isinstance(answer, dict) else None
    items = [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    kept, _ = textsearch.verify_answer(dict(answer=items[:5]), found, '2099-12-31')
    return [s for s in kept if not ADVICE_WORDS.search(s['text'])
            and all(year in s['quote'] for year in re.findall(r'\b(?:19|20)\d\d\b', s['text']))]


def answer(question, ticker, model=codex, state=None):
    """Up to three checked sentences and the advice word; quotes and links are kept for «подробнее» (details)."""
    state = {} if state is None else state
    f = firm(ticker)
    try:
        found = passages(f, question)
    except (RuntimeError, OSError) as error:
        state['details'] = card_message(f)
        return f'Годовой отчет не прочитан: {error}\n' + short_card(f)
    data = dict(question=question, passages=[dict(id=p['id'], place=p['place'], text=p['text']) for p in found])
    try:
        raw = model((ROOT / 'prompts' / 'chat_answer.txt').read_text() + '\n' + json.dumps(data, ensure_ascii=False))
    except ModelDown as error:
        state['details'] = card_message(f)
        return f'Модель недоступна: {error}.\n' + short_card(f)
    kept = checked(raw, found)[:3]
    if not kept:
        state['details'] = card_message(f)
        return 'Ответа с цитатой в отчете не нашлось.\n' + short_card(f)
    by_id = {p['id']: p for p in found}
    long = [f"{f['ticker']}: на чем основан ответ. Смысл перевода проверь по ссылке."]
    for s in kept:
        p = by_id[s['ids'][0]]
        link = named(p['link'], 'открыть в SEC') if p['link'].startswith('https://www.sec.gov/') else p['link']
        long += ['', f"- {s['text']}", f"  «{s['quote']}»", f"  {p['place']} {link}".rstrip()]
    state['details'] = '\n'.join(long + [END])
    word, why = advice(f['card'], f['events'], f.get('history'), price_view(f)[0])
    return '\n'.join([f"{f['ticker']}:"] + [s['text'] for s in kept]
                     + [f'Совет программы: {word} - {why}.', 'Цитаты и ссылки: напиши «подробнее».'])


def tickers_in(text):
    """Capital words of the message that SEC knows as tickers."""
    table = cards.tickers()
    return [w for w in re.findall(r'\b[A-Z]{1,5}(?:-[A-Z])?\b', text) if w in table]


def pick_action(text, state, model):
    """The model only fills a small form; code checks every field before anything happens."""
    data = dict(message=text, portfolio=portfolio(), last_ticker=state.get('last'))
    raw = model((ROOT / 'prompts' / 'chat_action.txt').read_text() + '\n' + json.dumps(data, ensure_ascii=False))
    raw = raw if isinstance(raw, dict) else {}
    action = raw.get('action') if raw.get('action') in ACTIONS else 'none'
    ticker = str(raw.get('ticker') or '').strip().upper()
    if not re.fullmatch(r'[A-Z]{1,5}(-[A-Z])?', ticker):
        ticker = ''
    return action, ticker, raw


def show_card(ticker, state):
    if ticker not in cards.tickers():
        return f'SEC не знает тикера {ticker}.'
    f = firm(ticker)
    state['last'], state['details'] = ticker, card_message(f)
    return short_card(f)


def show_summary(state):
    text, picture = daily_summary()
    state.pop('details', None)
    return (text, picture) if picture else text


def act(action, ticker, raw, text, state, model):
    if action == 'summary':
        return show_summary(state)
    if action == 'portfolio':
        return 'Твои компании (виртуальный портфель): ' + (', '.join(map(label, portfolio())) or 'пусто')
    if action == 'none' and TRADE_WORDS.search(text):
        no = 'Советов купить или продать не даю.'
        if ticker and ticker in cards.tickers():
            return no + ' Что есть по отчетам:\n' + show_card(ticker, state)
        return no + ' Напиши тикер, покажу, что в отчетах.'
    ticker = ticker or (state.get('last') if action in ('card', 'question', 'hypothesis') else '')
    if action == 'none' or not ticker:
        return 'Не понял, что сделать или о какой компании речь.\n' + HELP
    if action in ('add', 'remove'):
        return propose([(ticker, action == 'add')], state)
    if ticker not in cards.tickers():
        return f'SEC не знает тикера {ticker}.'
    state['last'] = ticker
    if action == 'card':
        return show_card(ticker, state)
    if action == 'question':
        return answer(text, ticker, model, state)
    statement, condition = (str(raw.get(k) or '').strip() for k in ('statement', 'refuted_if'))
    days = raw.get('days')
    if not (5 <= len(statement) <= 300 and 5 <= len(condition) <= 300 and type(days) is int and 1 <= days <= 365):
        return 'Для гипотезы нужно: что ожидаешь, за сколько дней и что это опровергнет.'
    if ADVICE_WORDS.search(statement):
        return 'Это совет о сделке, такое не записываю.'
    return add_hypothesis(ticker, statement, days, condition)


def reply(text, state, model=codex):
    """One message in, one answer out: a text, or (text, picture)."""
    low = text.lower().strip().lstrip('/')
    pending = state.pop('pending', None)                  # only the very next message can confirm
    if low.rstrip('.!') == 'да':
        if not pending:
            return 'Нечего подтверждать.'
        return '\n'.join(change_portfolio(ticker, add) for ticker, add in pending)
    if low in ('start', 'help', 'помощь'):
        return HELP
    if low in ('подробнее', 'детали'):
        if state.get('details'):
            return state['details']
        known, _ = hypotheses.read_journal()
        return '\n\n'.join(map(hypotheses.block, known.values())) or 'Сначала напиши тикер.'
    if low in ('сводка', 'digest'):
        return show_summary(state)
    if low in ('портфель', 'portfolio'):
        return act('portfolio', '', {}, text, state, model)
    if low in ('гипотезы', 'journal'):
        state.pop('details', None)
        return hypothesis_lines()
    if re.fullmatch(r'(\s*([+-]|add |remove )\s*[A-Za-z]{1,5}(-[A-Za-z])?\s*[,;]?)+', text, re.I):
        signed = re.findall(r'([+-]|add |remove )\s*([A-Za-z]{1,5}(?:-[A-Za-z])?)', text, re.I)
        return propose([(t.upper(), sign.strip().lower() in ('+', 'add')) for sign, t in signed[:12]], state)
    asked = re.fullmatch(r'(?:напиши|покажи|разбери|открой|пришли)(?: мне)?(?: про| по)?\s+\$?([A-Za-z]{1,5}(?:-[A-Za-z])?)[\s.!?]*',
                         text.strip(), re.I)
    if asked:
        return show_card(asked.group(1).upper(), state)
    if re.fullmatch(r'\$?[A-Za-z]{1,5}(-[A-Za-z])?', text.strip()):
        return show_card(text.strip().lstrip('$').upper(), state)
    try:
        return act(*pick_action(text, state, model), text, state, model)
    except ModelDown as error:
        ticker = next(iter(tickers_in(text)), None)
        hint = f'Модель недоступна: {error}. Без нее работают: +ТИКЕР, -ТИКЕР, портфель, сводка, тикер.'
        return hint + ('\n' + show_card(ticker, state) if ticker else '')


def split(text, limit=3900):
    parts, current = [], ''
    for line in text.split('\n'):
        while len(line) > limit:
            parts.append(current) if current else None
            parts.append(line[:limit])
            current, line = '', line[limit:]
        if current and len(current) + len(line) + 1 > limit:
            parts.append(current)
            current = line
        else:
            current = f'{current}\n{line}' if current else line
    return parts + [current] if current else parts


def contact_from(env_file):
    """Uses the SEC contact kept next to the settings file, if this folder has none."""
    path = Path(env_file).expanduser().resolve()
    contact = path.parent / 'sec_contact.txt'
    if not sec.declared() and contact.exists():
        os.environ['FILING_UA'] = contact.read_text().strip()
    return path


def prepare(env_file=None):
    """Settings for the chat. Values are read by the program and never printed."""
    if env_file:
        os.environ['NOTIFY_ENV'] = str(contact_from(env_file))
    env = notify.settings()
    if not env.get('TELEGRAM_TOKEN') or not env.get('TELEGRAM_CHAT_ID'):
        raise SystemExit('Нет настроек Telegram. Сделай: python3 scripts/telegram_setup.py, или укажи --env ПУТЬ_К_.env')
    return env


def post(env, text):
    for part in split(text):
        notify.deliver(env, part)


def deliver(env, out):
    text, picture = out if isinstance(out, tuple) else (out, None)
    post(env, text)
    if picture:
        notify.photo(env, picture, f'Сводка {cards.today()}')


def push(env, ticker=''):
    """Today's summary once, and one short card if a ticker is given."""
    text, picture = daily_summary()
    post(env, text)
    mark_sent()                                           # from here on a retry must not send it again
    if picture:
        try:
            notify.photo(env, picture, f'Сводка {cards.today()}')
        except (RuntimeError, OSError):
            picture = None
    print('Отправлено в Telegram: сводка' + (' и картинка.' if picture else ', без картинки.'))
    if ticker:
        post(env, short_card(firm(ticker)))
        print('Отправлено в Telegram: разбор ' + ticker.upper() + '.')
    return 0


def state_file():
    path = ROOT / 'data' / 'summary_state.json'
    return path, json.loads(path.read_text()) if path.exists() else {}


def mark_sent():
    path, state = state_file()
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(dict(state, sent=cards.today())))


def morning(env, at):
    """Sends the summary once a day, at or after the given time, while the bot runs."""
    if not at or f'{app.now():%H:%M}' < at or state_file()[1].get('sent') == cards.today():
        return False
    deliver(env, daily_summary())
    mark_sent()
    return True


def serve(env, model=codex, pause=5, at=''):
    chat = env['TELEGRAM_CHAT_ID'].strip()
    state, offset, started = {}, None, time.time()
    print('Бот работает. Напиши ему в Telegram. Остановить: Control+C.', flush=True)
    if os.environ.get('COPILOT_OUT'):                     # the synced copy is checked at once, not tomorrow
        try:
            print('Файл для Copilot записан:', ', '.join(map(str, copilot()[1:])) or 'только в data/copilot', flush=True)
        except Exception as error:
            print('Файл для Copilot не записан:', type(error).__name__, flush=True)
    if at:
        print(f'Сводка уйдет сама раз в день после {at}, пока это окно открыто.', flush=True)
    retry = 0
    while True:
        if time.time() >= retry:
            try:
                if morning(env, at):
                    print(f'{app.now():%H:%M:%S}', 'ежедневная сводка отправлена', flush=True)
            except Exception as error:                    # the chat must stay alive
                retry = time.time() + 900
                print(f'{app.now():%H:%M:%S}', 'сводка не отправлена, повтор через 15 минут:', type(error).__name__, flush=True)
        try:
            updates = notify.telegram(env['TELEGRAM_TOKEN'].strip(), 'getUpdates', timeout=10,
                                      **({'offset': offset} if offset else {}))
        except notify.Conflict:
            print('Этого бота уже читает другая программа (или включен webhook). Останови ее и запусти снова.')
            return 1
        except RuntimeError:
            print(f'Нет связи с Telegram или неверный токен. Повтор через {pause} с.', flush=True)
            time.sleep(pause)
            continue
        for update in updates or []:
            offset = update['update_id'] + 1
            message = update.get('message') or {}
            where = message.get('chat') or {}
            text = (message.get('text') or '').strip()
            if str(where.get('id')) != chat or where.get('type') != 'private':
                continue                                  # strangers get nothing
            if not text or message.get('date', 0) < started - 600:
                continue
            print(f'{app.now():%H:%M:%S}', 'получено сообщение, готовлю ответ', flush=True)
            try:
                if len(text) > 500:
                    raise ValueError('сообщение длиннее 500 знаков')
                out = reply(text, state, model)
            except Exception as error:                    # the chat must stay alive
                out = f'Не получилось: {type(error).__name__}: {error}'[:800]
            try:
                deliver(env, out)
                print(f'{app.now():%H:%M:%S}', 'ответ отправлен', flush=True)
            except RuntimeError:
                print(f'{app.now():%H:%M:%S}', 'ответ не доставлен: нет связи с Telegram', flush=True)
