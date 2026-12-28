"""The daily summary: a short text to read and one picture under it."""
import html
import io
import json
import re
import shutil
import subprocess
import tempfile
import textwrap
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from pathlib import Path

import app
import cards
import company
import hypotheses
import market

ROOT = app.ROOT
NEWS = {('ФРС', 'rate'): 'ФРС объявила решение по ставке', ('ЕЦБ', 'rate'): 'ЕЦБ объявил решение по ставке',
        ('ФРС', 'proposal'): 'ФРС предложила изменить правила', ('ФРС', 'final'): 'ФРС приняла окончательное правило',
        ('ЕЦБ', 'stability'): 'ЕЦБ: о финансовой устойчивости'}
CHROMES = ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
           '/Applications/Chromium.app/Contents/MacOS/Chromium',
           '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
           '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser')


def news(today):
    out, failed = [], []
    for name in hypotheses.FEEDS:
        try:
            items = hypotheses.feed_items(name, hypotheses.feed_bytes(name, offline=False))
        except (ValueError, RuntimeError, OSError, ET.ParseError):
            failed.append(name)
            continue
        for item in items:
            if today - timedelta(days=13) <= item['day'] <= today:
                out += [(item['day'], NEWS[(name, rule[0])], item['link'])
                        for rule in hypotheses.match(item) if (name, rule[0]) in NEWS]
    return sorted(out, reverse=True), failed


def bench_prices(key, today):
    """The whole market for comparison; [] when it could not be read."""
    try:
        return market.prices(market.limits()['market'], key, today)
    except (RuntimeError, ValueError, KeyError, OSError):
        return []


def quotes(ticker, key, today, bench):
    """(movement, last day, last close) of one share."""
    points = market.prices(ticker, key, today)
    try:
        share_splits = market.splits(ticker, key, today)
    except (RuntimeError, ValueError, KeyError, OSError):
        share_splits = ()                     # a very sharp move is then shown as «проверь дробление» (check for a split)
    return market.movement(points, bench, share_splits), points[-1][0], points[-1][1]


def collect(tickers, get=company.firm):
    today = date.fromisoformat(cards.today())
    key = market.price_key()
    bench = bench_prices(key, today) if key else []
    firms, failed, price_error = [], [], ''
    for ticker in tickers:
        try:
            f = get(ticker)
        except (KeyError, ValueError, RuntimeError, OSError):
            failed.append(ticker)
            continue
        view, day, close = dict(all=[], big=None, month=None, notable=None), None, None
        if key and not price_error:
            try:
                view, day, close = quotes(ticker, key, today, bench)
            except (RuntimeError, ValueError, KeyError, OSError) as error:
                price_error = str(error)
        card, big = f['card'], view['big']
        word, why = company.advice(card, f['events'], f.get('history'), big)
        name, business = company.profile(ticker, card.get('name'), card.get('sic'))
        firms.append(dict(
            ticker=ticker, cik=f['cik'], word=word, why=why, name=name, business=business,
            revenue=f['revenue'], cash=f['cash'], report=card.get('latest_report'), flags=card['flags'],
            docs=f.get('docs', []), figures={n: card['indicators'][n] for n in ('Equity', 'Operating cash flow')},
            filings=[(r['filed'], r['form'], r['url']) for r in f['filings']],
            price=view['month']['move'] if view['month'] else None, price_day=str(day), close=close,
            moves=view['all'], big=big, notable=view['notable'],
            cause=company.cause(f.get('filed', []), big['since']) if big else ''))
    items, feeds_failed = news(today)
    return dict(today=today, firms=firms, failed=failed, indicators=market.indicators(today), news=items,
                feeds_failed=feeds_failed, has_key=bool(key), price_error=price_error,
                market_name=market.limits()['market'])


def percent(x):
    return f'{x * 100:+.0f}%'


def ru(x, digits=1):
    return f'{x:.{digits}f}'.replace('.', ',')


def points_of(data, word):
    return next((points for title, _, points, _ in data['indicators'] if word in title and points), None)


def month_change(points):
    return points[-1][1] - points[-22 if len(points) > 21 else 0][1]


def stock(x):
    """A Russian phrase such as 'акция за месяц подорожала на 4%' (the share rose 4% in a month)."""
    if abs(x) >= 0.4:       # the free data is not adjusted for share splits
        return 'цена акции за месяц изменилась очень резко: проверь, не было ли дробления акций'
    return f"акция за месяц {'подорожала' if x >= 0 else 'подешевела'} на {abs(x) * 100:.0f}%"


def since(data, keep=True):
    """What the last summary of an earlier day already told; None before there is one."""
    path = ROOT / 'data' / 'summary_state.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    last, base, today = state.get('last'), state.get('base'), str(data['today'])
    if last and last['day'] < today:
        base = last
    if keep:
        rate = points_of(data, '10 лет')
        now = dict(day=today, links=[doc['link'] for f in data['firms'] for doc in f['docs']],
                   words={f['ticker']: f['word'] for f in data['firms']},
                   close={f['ticker']: f['close'] for f in data['firms'] if f['close']},
                   rate=rate[-1][1] if rate else None)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(state, last=now, base=base)))
    return base


def happened(data, base):
    """(ticker, phrase) for what the owner has not been told yet, the most serious first."""
    old = base or {}
    told, rows = set(old.get('links', ())), []
    order = list(company.EVENTS)
    for f in data['firms']:
        was = old.get('words', {}).get(f['ticker'])
        if was and was != f['word']:
            rows.append((-1, f['ticker'], f"было «{company.SHOWN[was]}», стало «{company.SHOWN[f['word']]}»."))
        for doc in f['docs']:
            what = None if doc['link'] in told else company.plain(doc)
            if what:
                rank = min((order.index(c) for c in doc['codes'] if c in order), default=len(order))
                rows.append((rank, f['ticker'], f"{company.short_date(doc['day'])} {what[0]}, {what[1]}."))
    return [(ticker, line) for _, ticker, line in sorted(rows, key=lambda row: row[0])]


def ordered(firms):
    return sorted(firms, key=lambda f: ('проверить', 'следить', 'ничего').index(f['word']))


def background(data):
    """Two short sentences about money in general and what they mean for these companies."""
    out = []
    rate, euro = points_of(data, '10 лет'), points_of(data, 'Евро')
    if rate:
        d = month_change(rate)
        owing = [f['name'] for f in data['firms']
                 if str(f['figures']['Equity'].get('value') or '').startswith('USD -')]
        if abs(d) < 0.05:
            out.append('Стоимость долга в США за месяц почти не изменилась.')
        else:
            worse = 'это хуже' if d > 0 else 'это легче'
            out.append(f"Брать в долг в США стало {'дороже' if d > 0 else 'дешевле'}"
                       + (f", {worse} для {', '.join(owing)}." if owing else '.'))
    if euro:
        d = month_change(euro) / (euro[-1][1] - month_change(euro))
        if abs(d) < 0.005:
            out.append('Курс евро почти не изменился.')
        else:
            out.append(f"Евро {'подешевел' if d < 0 else 'подорожал'} на {abs(d) * 100:.0f}%: твои американские "
                       f"акции в евро стали чуть {'дороже' if d < 0 else 'дешевле'}.")
    return ' '.join(out) or 'Ставки и курс сегодня не прочитаны.'


def sentence(words):
    return words[0].upper() + words[1:] + ('' if words.endswith('.') else '.')


def names(firms):
    found = [f['name'] for f in firms]
    return ' и '.join([', '.join(found[:-1]), found[-1]] if len(found) > 1 else found)


def block(f, news):
    """Everything about one company in one paragraph: the price, what happened, why it is watched."""
    move, said = f.get('big') or f.get('notable'), []
    unknown = f.get('cause', '').startswith('Причину')
    if move:
        said.append(('' if f.get('big') else 'заметно: ') + company.move_words(move) + '.')
    if f.get('big') and (unknown or not news):
        said.append(f['cause'])
    said += news[:2]
    if f['word'] != 'ничего' and not (f.get('big') and f['why'] == company.move_words(f['big'])):
        why = f['why'].split('; ')[-1] if news and '; ' in f['why'] else f['why'].split(': ')[0]
        said.append(sentence(why) if said else why + '.')
    if f.get('big') and news and not unknown:
        said.append('Из-за этого ли цена, из отчетов не видно.')
    return f"{f['name']}, {company.SHOWN[f['word']]}: {' '.join(said)}"


def headline(data):
    """(the main thing of the day, companies to look at); the text and the picture open with it."""
    firms = ordered(data['firms'])
    check = [f for f in firms if f['word'] == 'проверить']
    movers = sorted((f for f in firms if f.get('big')), key=lambda f: -f['big'].get('size', 0))
    main = []
    if check:
        main.append(f"Посмотри на {names(check)}.")
    up = [f for f in movers if f['big']['move'] >= 0]
    down = [f for f in movers if f['big']['move'] < 0]
    if movers:
        words = ([f'подорожали акции {names(up)}' if len(up) > 1 else f'подорожала акция {names(up)}'] if up else []) + (
            [f'подешевели акции {names(down)}' if len(down) > 1 else f'подешевела акция {names(down)}'] if down else [])
        main.append('Резко ' + ', '.join(words) + '.')
    if not check:
        main.append('Тревог не нашел, причина движения неясна.' if movers else 'Тревог нет.')
    return ' '.join(main), check or movers


def fresh_cause(why, cause):
    """The cause without repeating the filing that the reason has just named."""
    said = re.match(r'В эти дни она (.+) \((\d\d\.\d\d)\); ', cause)
    if said and said[1] in why and said[2] in why:
        return 'Из-за этого ли цена, из отчета не видно.'
    return cause


def text(data, new=(), notes=()):
    """One phone screen: the main thing, one paragraph per company that needs it, money, what to do."""
    firms = ordered(data['firms'])
    main, look = headline(data)
    lines = [f"Сводка {data['today']:%d.%m}. {main}", '']
    news = {}
    for ticker, phrase in new:
        news.setdefault(ticker, []).append(phrase)
    shown = [f for f in firms if f['word'] != 'ничего' or f['ticker'] in news]
    lines += [block(f, news.get(f['ticker'], [])) for f in shown]
    calm = [f for f in firms if f not in shown]
    if calm:
        noted = []
        for f in calm:
            move = f.get('notable')
            whole = f", весь рынок {percent(move['market'])}" if move and move['market'] is not None else ''
            noted.append(f['name'] + (f" (заметно: {percent(move['move'])} за месяц{whole})" if move else ''))
        lines.append('Спокойно: ' + ', '.join(noted) + '.')
    if not news:
        lines.append('Нового в отчетах с прошлой сводки нет.')
    if data['failed']:
        lines.append('Не прочитал: ' + ', '.join(data['failed']) + ', про них ничего сказать не могу.')
    lines += notes
    prices = '' if data['has_key'] and not data['price_error'] else (
        ' Цены акций сегодня получены не все.' if data['has_key'] else ' Цены акций пока не подключены.')
    money = background(data)
    lines += ['', 'Фон: ' + money[0].lower() + money[1:] + prices, '']
    todo = f"пришли мне {look[0]['ticker']}, покажу отчеты" if look else 'ничего'
    lines.append(f'Что делать: {todo}. Не инвестиционный совет.')
    return '\n'.join(lines)


def money_words(value):
    return value.replace('USD ', '').replace(',', ' ').replace(' million', ' млн долларов').replace(
        ' billion', ' млрд долларов')


def limits_words():
    lim = market.limits()
    return (f"Пороги: движение акции за день от {lim['day']}%, за неделю от {lim['week']}% или за месяц от "
            f"{lim['month']}% - не меньше «следить»; за месяц от {lim['noticeable']}% - «заметно».")


def copilot_text(data, new=()):
    """For an assistant that reads files. No keys, no chat, no broker data."""
    priced = any(f['price'] is not None for f in data['firms'])
    called = {f['ticker']: f['name'] for f in data['firms']}
    lines = [f"# Виртуальный портфель. Собрано {app.now():%Y-%m-%d %H:%M} по Праге", '',
             'Сигнал ставит программа по правилам: следить / проверить / ничего. Это не инвестиционный совет.',
             limits_words(),
             'Чего в файле нет: ' + ('' if priced else 'цен акций, ') +
             'данных брокера, новостных сайтов, прогнозов и советов о сделках.', '',
             '## Что нового'] + ([f"- {called.get(ticker, ticker)}: {line}" for ticker, line in new]
                             or ['- с прошлой сводки ничего нового']) + ['']
    for f in ordered(data['firms']):
        lines += [f"## {f['name']} ({f['ticker']})", f"- Чем занята: {f['business']}", f"- Сигнал: {f['word']}",
                  f"- Причина: {f['why']}"]
        if f.get('moves'):
            lines.append(f"- Акция (по {f['price_day']}, Alpha Vantage): " + '; '.join(
                f"за {r['window']} {percent(r['move'])}" + (
                    f" (весь рынок {percent(r['market'])})" if r['market'] is not None else '') for r in f['moves']))
        if f.get('big'):
            lines.append(f"- Движение цены: {company.move_words(f['big'])}. {f['cause']}")
        for key, what in (('revenue', 'Продажи за год'), ('cash', 'Деньги от самой работы за год')):
            if f[key] is not None:
                lines.append(f'- {what}: {percent(f[key])} к прошлому году (по годовому отчету)')
        for key, what in (('Equity', 'Имущество минус долги'), ('Operating cash flow', 'Деньги от самой работы, за год')):
            v = f['figures'][key]
            if v['value'] is not None:
                lines.append(f"- {what}: {money_words(v['value'])} (на {v['note'][:10]})")
        lines.append('- Расчеты риска банкротства (Altman, Ohlson, Zmijewski): ' + (
            'тревогу подают ' + ', '.join(f['flags']) if f['flags'] else 'сигнала тревоги нет'))
        if f['report']:
            lines.append(f"- SEC, {f['report']['form']} от {f['report']['filed']}: {f['report']['url']}")
        lines += [f'- Новое {form} от {day}: {url}' for day, form, url in f['filings'][:2]]
        if not f['report'] and not f['filings']:
            lines.append(f"- SEC, список документов: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={int(f['cik'])}")
        lines.append('')
    if data['failed']:
        lines += ['Не прочитаны: ' + ', '.join(data['failed']), '']
    lines += ['## Фон', background(data), '',
              '## Решения ФРС и ЕЦБ за 14 дней (прямая связь с этими компаниями не установлена)']
    if data['feeds_failed']:
        lines.append('- не прочитана лента: ' + ', '.join(data['feeds_failed']))
    for row in [f'- {day} {label} {link}' for day, label, link in data['news']] or ['- по правилам ничего важного']:
        if len('\n'.join(lines + [row])) < 7900:
            lines.append(row)
    return ('\n'.join(lines) + '\n')[:7999]


def docx(markdown):
    """The same text as a Word file: Copilot Studio reads .docx from OneDrive, not .md."""
    rows = []
    for line in markdown.split('\n'):
        level = len(line) - len(line.lstrip('#'))
        size = {1: 32, 2: 28}.get(level)
        bold = f'<w:rPr><w:b/><w:sz w:val="{size}"/></w:rPr>' if size else ''
        words = html.escape(line[level:].strip() if size else line, quote=False)
        rows.append(f'<w:p><w:r>{bold}<w:t xml:space="preserve">{words}</w:t></w:r></w:p>')
    package = 'http://schemas.openxmlformats.org/package/2006'
    office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    parts = {
        '[Content_Types].xml': f'<Types xmlns="{package}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        '_rels/.rels': f'<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" '
            f'Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>',
        'word/document.xml': '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{"".join(rows)}</w:body></w:document>'}
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, xml in parts.items():
            archive.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml)
    return packed.getvalue()


def copilot_file(data, new=(), out=None):
    """Writes data/copilot/portfolio.md, and a copy to `out` (a file or a folder) when given.
    A folder, for example one that OneDrive syncs, also gets portfolio.docx."""
    body = copilot_text(data, new)
    paths = [ROOT / 'data' / 'copilot' / 'portfolio.md']
    if out:
        target = Path(out).expanduser()
        paths += [target / 'portfolio.md', target / 'portfolio.docx'] if target.is_dir() else [target]
    written = []
    for path in paths:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(docx(body) if path.suffix == '.docx' else body.encode('utf-8'))
        except OSError as error:
            if path == paths[0]:
                raise
            print(f'Копия для помощника не записана ({type(error).__name__}): {path}', flush=True)   # the summary still goes
            continue
        written.append(path)
    return written


# One palette for the picture, the web page, the map and the diagrams.
INK, MUTE, LINE, PAPER, DATA = '#16212c', '#566470', '#d9e0e6', '#f3f5f7', '#1d5aa6'
STATE = {'проверить': ('#b42318', '#b42318', '#fdecea'),   # bar, word, tint behind the word
         'следить': ('#d18b00', '#8a5300', '#fff1d6'),
         'ничего': ('#17703f', '#17703f', '#e5f4ea')}


def width_of(s, size, bold=False):
    """Estimated width in pixels of a line in the system font, a little generous."""
    units = sum(0.3 if c in " .,:;!'|()ilIj" else 0.86 if c in 'ШЩЖЮФЫМMWmw%▲▼шщжюфы' else
                0.68 if c.isupper() else 0.57 for c in s)
    return units * size * (1.07 if bold else 1)


def lines_of(s, room, size, bold=False):
    """Words of `s` in lines no wider than `room`; nothing is cut off."""
    out = ['']
    for word in s.split(' '):
        longer = f'{out[-1]} {word}'.strip()
        if out[-1] and width_of(longer, size, bold) > room:
            out.append(word)
        else:
            out[-1] = longer
    return [line for line in out if line]


def capital(s):
    return s[:1].upper() + s[1:]


def price_mark(f):
    """(large figure, small caption) of one share for the picture; ('', '') without a price."""
    move = f.get('big') or f.get('notable')
    x = move['move'] if move else f['price']
    if x is None:
        return '', ''
    if abs(x) >= 0.4:       # the free data is not adjusted for share splits
        return '', 'цена изменилась очень резко: проверь, не было ли дробления акций'
    market_part = f", рынок {percent(move['market'])}" if move and move.get('market') is not None else ''
    noted = 'заметно ' if move and not f.get('big') else ''
    return (f"{'▲' if x >= 0 else '▼'} {abs(x) * 100:.0f}%",
            f"{noted}за {move['window'] if move else 'месяц'}{market_part}")


def page(data):
    """The picture, upright for a phone: the main thing, the companies grouped by the word, each with its
    price move large and short lines of reason, then money in general with what it means."""
    width, edge = 600, 18
    left, right = edge + 30, width - edge - 18
    parts = []

    def say(x, y, s, size, color=INK, anchor='start', bold=False, room=0):
        shown = html.escape(str(s))
        if shown[:1] in '▲▼':                                # the arrow is smaller than the number
            shown = f'<tspan font-size="{size * 0.65:.0f}">{shown[0]}</tspan>{shown[1:]}'
        kept = f' data-room="{room:.0f}"' if room else ''
        parts.append(f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                     f'font-weight="{"bold" if bold else "normal"}"{kept}>{shown}</text>')

    def box(x, y, w, h, fill, radius=0, stroke=''):
        edge_line = f' stroke="{stroke}"' if stroke else ''
        return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{radius}" fill="{fill}"{edge_line}/>'

    def lines(x, y, s, room, size, color=INK, bold=False, leading=6):
        """Writes the wrapped text under the baseline `y`; returns the last baseline."""
        for row in lines_of(s, room, size, bold):
            y += size + leading
            say(x, y, row, size, color, bold=bold, room=room)
        return y

    say(edge, 36, f"Твои компании, {data['today']:%d.%m.%Y}", 19, MUTE)
    main = headline(data)[0]
    for f in data['firms']:
        if len(f['name']) <= 24:                             # a short name is not broken over two lines
            main = main.replace(f['name'], f['name'].replace(' ', '\xa0'))
    y = lines(edge, 40, main, width - 2 * edge, 29, bold=True)
    if data['failed']:
        y = lines(edge, y + 2, 'Не прочитал: ' + ', '.join(data['failed']) + ', про них ничего сказать не могу.',
                  width - 2 * edge, 19, STATE['следить'][1])
    if not data['has_key'] or data['price_error']:
        y = lines(edge, y + 2, 'Цены акций сегодня получены не все.' if data['has_key']
                  else 'Цены акций пока не подключены.', width - 2 * edge, 19, MUTE)
    y += 18

    firms = ordered(data['firms'])
    for word in ('проверить', 'следить', 'ничего'):
        group = [f for f in firms if f['word'] == word]
        if not group:
            continue
        bar, color, tint = STATE[word]
        top, at = y, len(parts)
        wide = width_of(company.SHOWN[word], 20, True) + 28
        parts.append(box(left, top + 12, wide, 30, tint, 15))
        say(left + wide / 2, top + 34, company.SHOWN[word], 20, color, 'middle', True)
        usual = group[0]['why'] if word == 'ничего' else ''
        note = 'открой разбор и проверь' if word == 'проверить' else usual
        y = top + 42
        if note:
            if width_of(note, 19) <= right - left - wide - 12:
                say(left + wide + 12, top + 34, note, 19, color if word == 'проверить' else MUTE,
                    bold=word == 'проверить')
            else:
                y = lines(left, y, capital(note), right - left, 19, MUTE)
        for number, f in enumerate(group):
            big, why, (figure, caption) = f.get('big'), f['why'], price_mark(f)
            if number:
                parts.append(f'<line x1="{left}" y1="{y + 14:.0f}" x2="{right}" y2="{y + 14:.0f}" stroke="{LINE}"/>')
                y += 16
            size = 38 if big else 28
            room = right - left - (width_of(figure, size, True) + 14 if figure else 0)
            if figure:
                say(right, y + 40, figure, size, anchor='end', bold=True)
            name_end = lines(left, y + 4, f['name'], room, 27, bold=True, leading=5)
            row = name_end + 25
            small = lines_of(caption, 290, 18) if figure else []
            say(left, row, f['business'], 19, MUTE, room=right - left - (width_of(small[0], 18) + 14 if small else 0))
            for i, part in enumerate(small):
                say(right, row + i * 23, part, 18, MUTE, 'end')
            y = row + max(len(small) - 1, 0) * 23
            if caption and not figure:                       # a warning instead of a number
                y = lines(left, y + 2, capital(caption), right - left, 19, STATE['следить'][1])
            y += 4
            repeated = (word == 'ничего' and why == usual) or (big and why == company.move_words(big))
            if not repeated:
                for piece in why.split('; '):
                    y = lines(left, y + 2, capital(piece), right - left, 21)
            if f.get('cause'):
                y = lines(left, y + 2, fresh_cause(why, f['cause']), right - left, 19, MUTE)
        y += 18
        parts.insert(at, box(edge, top, width - 2 * edge, y - top, '#ffffff', 10, LINE)
                     + box(edge + 11, top + 14, 6, y - top - 28, bar, 3))
        y += 10

    charts = (('10 лет', 'Ставка по долгу США на 10 лет, % в год', lambda v: ru(v) + '%'),
              ('Евро', 'Сколько долларов стоит 1 евро', lambda v: ru(v, 2)))
    top, at = y, len(parts)
    inner = edge + 14
    for number, (word, title, show) in enumerate(charts):
        if number:
            parts.append(f'<line x1="{inner}" y1="{y + 14:.0f}" x2="{right}" y2="{y + 14:.0f}" stroke="{LINE}"/>')
            y += 16
        say(inner, y + 30, title, 19, bold=True)
        points = points_of(data, word)
        if not points:
            say(inner, y + 60, 'нет данных', 19, MUTE)
            y += 66
            continue
        say(inner, y + 74, show(points[-1][1]), 34, bold=True)
        values = [v for _, v in points]
        low, high = min(values), max(values)
        start, end = inner + 130, right - 6
        xy = [(start + j * (end - start) / max(len(values) - 1, 1),
               y + 84 - (v - low) / ((high - low) or 1) * 40) for j, v in enumerate(values)]
        month = len(values) - 22 if len(values) > 21 else 0
        for run, color, thick in ((xy[:month + 1], '#9aa7b2', 2), (xy[month:], DATA, 3)):
            drawn = ' '.join(f'{a:.1f},{b:.1f}' for a, b in run)
            parts.append(f'<polyline points="{drawn}" fill="none" stroke="{color}" stroke-width="{thick}" '
                         'stroke-linejoin="round" stroke-linecap="round"/>')
        parts.append(f'<circle cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" r="5" fill="{DATA}" stroke="#ffffff" '
                     'stroke-width="2"/>')
        say(right, y + 106, f'с {points[0][0]:%d.%m} по {points[-1][0]:%d.%m}, синим - последний месяц', 17,
            MUTE, 'end')
        d = month_change(points)
        if word == 'Евро':
            meaning = 'Что это значит: ' + (
                'евро подорожал, в евро твои американские акции из-за курса стали чуть дешевле.' if d >= 0.005 else
                'евро подешевел, в евро твои американские акции из-за курса стали чуть дороже.' if d <= -0.005 else
                'евро почти не изменился.')
        else:
            meaning = 'Что это значит: ' + (
                'за месяц брать в долг стало дороже, это хуже для компаний с большими долгами.' if d >= 0.05 else
                'за месяц брать в долг стало дешевле, это легче для компаний с долгами.' if d <= -0.05 else
                'за месяц стоимость долга почти не изменилась.')
        y = lines(inner, y + 110, meaning, right - inner, 20)
    y += 16
    parts.insert(at, box(edge, top, width - 2 * edge, y - top, '#ffffff', 10, LINE))

    priced = any(f['price'] is not None for f in data['firms'])
    y = lines(edge, y + 6, 'Источники: SEC EDGAR, Минфин США, ЕЦБ'
              + (', Alpha Vantage (весь рынок - фонд SPY)' if priced else '') + '. Не инвестиционный совет.',
              width - 2 * edge, 17, MUTE)
    height = int(y + 18)
    source = (f'<!doctype html><meta charset="utf-8"><style>body{{margin:0;background:{PAPER};font-family:'
              '-apple-system,Helvetica,Arial,sans-serif}svg{display:block}</style>'
              f'<svg width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">'
              + box(0, 0, width, height, PAPER) + ''.join(parts) + '</svg>'
              '<script>for (const t of document.querySelectorAll("text[data-room]"))'
              ' if (t.getComputedTextLength() > t.dataset.room) {'
              ' t.setAttribute("textLength", t.dataset.room); t.setAttribute("lengthAdjust", "spacingAndGlyphs") }'
              '</script>')       # a wider font than the estimate is squeezed, never cut off
    return source, width, height


def render(data, chrome=None):
    """PNG of the picture through a headless browser of this computer, or None if there is none."""
    chrome = chrome or next((p for p in CHROMES if Path(p).exists()), None) or next(
        filter(None, map(shutil.which, ('google-chrome', 'chromium', 'chromium-browser'))), None)
    source, width, height = page(data)
    folder = ROOT / 'out'
    folder.mkdir(exist_ok=True)
    (folder / 'summary.html').write_text(source, encoding='utf-8')
    png = folder / 'summary.png'
    if not chrome:
        return None
    if png.exists():
        png.replace(folder / 'summary.previous.png')   # an old picture must not pass for today's
    with tempfile.TemporaryDirectory() as profile:
        try:
            subprocess.run([chrome, '--headless', '--disable-gpu', '--hide-scrollbars', '--no-first-run',
                            '--force-device-scale-factor=2', f'--user-data-dir={profile}',
                            f'--window-size={width},{height}', f'--screenshot={png}',
                            (folder / 'summary.html').as_uri()], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            pass                                          # the file check below decides
    return png if png.exists() and png.stat().st_size else None
