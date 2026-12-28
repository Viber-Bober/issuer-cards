"""One company for the chat and the daily summary: plain name, figures, the advice word, one reason,
what its filings say in plain words and what may stand next to a price move."""
from datetime import date, timedelta
import html
import re

import cards
import hypotheses
import sec

FORMULAS = ("Altman Z''", 'Ohlson O', 'Zmijewski X')
SHOWN = {'проверить': 'проверить', 'следить': 'следить', 'ничего': 'спокойно'}   # words the owner reads
# checked against the industry code (SIC) that SEC gives each company
COMPANIES = {'DTM': ('DT Midstream', 'газопроводы'), 'RPM': ('RPM International', 'краски и герметики'),
             'FICO': ('Fair Isaac', 'кредитные оценки'), 'MSM': ('MSC Industrial', 'инструмент для заводов'),
             'SCCO': ('Southern Copper', 'медь')}
INDUSTRIES = ((1, 9, 'сельское хозяйство'), (10, 14, 'добыча'), (15, 17, 'строительство'), (20, 21, 'еда и напитки'),
              (22, 27, 'одежда, мебель, бумага'), (28, 28, 'химия и лекарства'), (29, 29, 'переработка нефти'),
              (30, 34, 'материалы и металл'), (35, 35, 'машины и компьютеры'), (36, 36, 'электроника'),
              (37, 37, 'транспортная техника'), (38, 38, 'приборы и медтехника'), (39, 39, 'разные товары'),
              (40, 47, 'перевозки'), (48, 48, 'связь'), (49, 49, 'электричество, газ и вода'),
              (50, 51, 'оптовая торговля'), (52, 59, 'магазины и рестораны'), (60, 64, 'банки и страхование'),
              (65, 67, 'недвижимость и вложения'), (70, 79, 'услуги и программы'), (80, 80, 'медицина'),
              (82, 89, 'деловые услуги'))
# filing item number -> (what happened, what it means). The order is the order of seriousness.
EVENTS = {'1.03': ('объявила о банкротстве или внешнем управлении', 'это серьезная тревога'),
          '4.02': ('сообщила, что прошлой отчетности нельзя доверять', 'старые цифры могут измениться'),
          '2.04': ('сообщила, что долг могут потребовать раньше срока', 'важно, хватит ли денег'),
          '3.01': ('получила предупреждение от биржи', 'акции могут снять с торгов'),
          '4.01': ('сменила проверяющего отчетность (аудитора)', 'стоит узнать почему'),
          '2.06': ('списала часть стоимости имущества', 'прибыль будет меньше'),
          'NT 10-K': ('не сдала вовремя годовой отчет', 'это тревожный знак'),
          'NT 10-Q': ('не сдала вовремя квартальный отчет', 'это тревожный знак'),
          '2.05': ('объявила сокращения', 'будут разовые расходы'),
          '2.01': ('купила или продала крупную часть бизнеса', 'компания меняется'),
          '1.01': ('заключила крупный договор', 'не тревога'),
          '2.03': ('взяла на себя новый долг', 'долгов стало больше'),
          '1.02': ('расторгла крупный договор', 'важно, чем его заменят'),
          '5.02': ('сменила кого-то из руководителей', 'не тревога'),
          '10-K': ('выпустила годовой отчет', 'свежие цифры есть в разборе'),
          '10-Q': ('выпустила квартальный отчет', 'свежие цифры есть в разборе'),
          '2.02': ('объявила итоги квартала', 'свежие цифры есть в разборе'),
          '5.07': ('провела голосование акционеров', 'обычное событие')}


def profile(ticker, name='', sic=None):
    """(name, what it does) in plain words."""
    ticker = ticker.upper()
    if ticker in COMPANIES:
        return COMPANIES[ticker]
    group = int(sic) // 100 if str(sic or '').isdigit() else -1
    return name or ticker, next((what for low, high, what in INDUSTRIES if low <= group <= high), 'отрасль не указана')


def label(ticker):
    """'DT Midstream (DTM)'; only the ticker while the name is not known. Never asks the network."""
    ticker = ticker.upper()
    if ticker in COMPANIES:
        return f'{COMPANIES[ticker][0]} ({ticker})'
    try:
        name = sec.jget(sec.submissions_url(cards.to_cik(ticker)), offline=True)['name']
    except (KeyError, ValueError, RuntimeError, OSError):
        return ticker
    return f'{name} ({ticker})'


def text_of(link):
    try:
        raw = sec.get(link) or b''
    except (ValueError, RuntimeError, OSError):
        return ''
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', raw.decode('utf-8', 'replace'))))


def describe(codes, text=''):
    """(what happened, what it means); None when the filing numbers say nothing by themselves."""
    key = next((k for k in EVENTS if k in codes), None)
    if key == '1.01':
        part = text[max(text.find('Item 1.01'), 0):][:2500]
        credit = re.search(r'(Revolving )?Credit Agreement', part)
        if credit:
            amount = re.search(r'\$([\d.]+) (billion|million)', part)
            revolving = bool(credit.group(1))
            what = (('заменила запасной кредит новым' if '1.02' in codes else 'договорилась о запасном кредите')
                    if revolving else 'подписала новый кредитный договор')
            if amount:
                number = amount.group(1).rstrip('0').rstrip('.') if '.' in amount.group(1) else amount.group(1)
                unit = 'млрд' if amount.group(2) == 'billion' else 'млн'
                what += f" {'до' if revolving else 'на'} {number.replace('.', ',')} {unit} долларов"
            return what, ('не тревога' if revolving else 'важны его условия')
    if key:
        return EVENTS[key]
    paid = re.search(r'declared an? (?:regular |quarterly |special )*(?:cash )?dividend of \$(\d+(?:\.\d+)?)', text, re.I)
    if paid:
        return f"объявила выплату акционерам ({paid.group(1).replace('.', ',')} доллара на акцию)", 'не тревога'
    return None


def plain(doc):
    """describe() for one filing of firm()['docs']; the text is read only when the numbers are not enough."""
    codes = doc['codes']
    needs_text = '1.01' in codes or not any(code in EVENTS for code in codes)
    return describe(codes, text_of(doc['link']) if needs_text else '')


def change(d, name):
    """Latest annual figure against the year before, as a share. None when it cannot be said honestly."""
    rows = cards.rows_by_period(d)
    ends = sorted((e for e in rows if name in rows[e]), reverse=True)[:2]
    if len(ends) < 2 or not 330 <= (date.fromisoformat(ends[0]) - date.fromisoformat(ends[1])).days <= 400:
        return None
    before = rows[ends[1]][name]
    return rows[ends[0]][name] / before - 1 if before > 0 else None


def annual(source, *tags):
    """{year: value at its latest date} from the annual reports, for the first tag that has any."""
    for tag in tags:
        units = source.get('facts', {}).get('us-gaap', {}).get(tag, {}).get('units', {}).get('USD', [])
        years = {}
        for r in units:
            if str(r.get('form', '')).startswith('10-K'):
                year, row = int(r['end'][:4]), (r['end'], r.get('filed', ''), r['val'])
                years[year] = max(row, years.get(year, row))
        if years:
            return {year: row[2] for year, row in years.items()}
    return {}


def history(source):
    """Since when equity has been below zero without a break, and what the reports say next to it."""
    equity = annual(source, 'StockholdersEquity')
    run = []
    for year in sorted(equity, reverse=True):
        if equity[year] >= 0:
            break
        run.append(year)
    if not run:
        return None
    latest, note = equity[run[0]], []
    bought = annual(source, 'TreasuryStockValue', 'TreasuryStockCommonValue')
    if bought.get(run[0], 0) > -latest:
        note.append('компания выкупила много своих акций')
    if len(run) > 1 and latest <= 1.8 * equity[run[1]]:
        note.append('за год разрыв вырос вдвое')
    return dict(since=run[-1], years=len(run), note=': ' + ', '.join(note) if note else '')


def firm(ticker):
    """Everything said about one company, from SEC filings as of today."""
    today = date.fromisoformat(cards.today())
    cik = cards.to_cik(ticker)
    source, subs = cards.load(cik, refresh=True)
    d = cards.build_dossier(cik, cards.derive(source), subs, today.isoformat(), context=False)
    d['derived_inputs'] = cards.derived_inputs(d, source)
    card = cards.make_card(d, subs, today.isoformat())
    start = today - timedelta(days=hypotheses.WINDOW - 1)
    far = today - timedelta(days=45)              # a month of prices needs the filings of that month
    reports = [r for r in cards.reports(subs, ('8-K', '10-Q', '10-K')) if far.isoformat() <= r['filed'] <= today.isoformat()]
    items = [item for item in hypotheses.sec_items(ticker, offline=True) if far <= item['day'] <= today]
    codes = {item['link']: item['codes'] for item in items}
    filed = [dict(day=r['filed'], link=r['url'], codes=codes.get(r['url']) or [r['form']]) for r in reports]
    filed += [dict(day=item['day'].isoformat(), link=item['link'], codes=item['codes'])
              for item in items if item['codes'][0].startswith('NT ')]
    filed.sort(key=lambda doc: doc['day'], reverse=True)
    events = []
    for item in (i for i in items if i['day'] >= start):
        for rule in hypotheses.match(item):
            what = EVENTS.get(rule[0], (item['title'],))[0]
            if rule[0] == '1.01':                  # say what the agreement is and why it is watched
                what = (plain(dict(codes=item['codes'], link=item['link'])) or (what,))[0]
                what += '; сколько из него взяли, покажет следующий отчет' if 'запасн' in what else (
                    '; условия покажет следующий отчет')
            events.append(dict(hypotheses.hypothesis(item, *rule, today=today), label=what))
    return dict(ticker=ticker.upper(), cik=cik, subs=subs, d=d, card=card,
                filings=[r for r in reports if r['filed'] >= start.isoformat()], events=events, filed=filed,
                docs=[doc for doc in filed if doc['day'] >= start.isoformat()], history=history(source),
                revenue=change(d, 'revenue'), cash=change(d, 'ocf'))


def short_date(day):
    return f'{day[8:10]}.{day[5:7]}'


def move_words(move):
    """A Russian phrase such as 'акция за месяц подорожала на 12%, весь рынок за то же время +2%'
    (the share rose 12% in a month, the whole market +2% over the same time)."""
    x, market = move['move'], move['market']
    if abs(x) >= 0.4:           # the free data may miss a share split
        return 'цена акции изменилась очень резко: проверь, не было ли дробления акций'
    words = f"акция за {move['window']} {'подорожала' if x >= 0 else 'подешевела'} на {abs(x) * 100:.0f}%"
    return words + (f', весь рынок {market * 100:+.0f}%' if market is not None else '')


def cause(filed, since):
    """What the company itself reported during the move. It is never called the reason."""
    order = list(EVENTS)
    told = [(doc, plain(doc)) for doc in filed if doc['day'] >= str(since)]
    told = [(doc, what) for doc, what in told if what]
    if not told:
        return 'Причину в отчетах не нашел.'
    doc, what = min(told, key=lambda pair: min((order.index(c) for c in pair[0]['codes'] if c in order),
                                                default=len(order)))
    return f"В эти дни она {what[0]} ({short_date(doc['day'])}); из-за этого ли цена, из отчета не видно."


def advice(card, events, past=None, big=None):
    """(word, one reason in plain words): the card rule, events of 14 days, then a sharp price move.
    Equity that has been below zero for three years or more is watched, not checked every day."""
    rule = card['rule']
    old = bool(past) and past['years'] >= 3 and (card.get('equity_usd') or 0) < 0
    if rule == 'S2':
        return 'проверить', 'за год сообщала о банкротстве, досрочном долге или ошибках в отчетности'
    if rule == 'S3' and not old:
        why = (['долгов и обязательств у нее больше, чем всего имущества'] if (card['equity_usd'] or 0) < 0 else []) + (
            ['расчет риска банкротства подает тревогу'] if card['flags'] else [])
        return 'проверить', why[0] if why else 'расчет риска подает тревогу'
    if rule.startswith('NOT'):
        return 'проверить', 'не хватает цифр для расчета, отчет надо смотреть самому'
    for h in events:
        if h['advice'] == 'проверить':
            return 'проверить', f"{short_date(h['published'])} {h['label']}"
    if rule == 'S3':
        return 'следить', f"долгов больше, чем имущества, так уже с {past['since']} года{past['note']}"
    for h in events:
        if h['advice'] == 'следить':
            return 'следить', f"{short_date(h['published'])} {h['label']}"
    if big:
        return 'следить', move_words(big)
    return 'ничего', 'тревожных новостей и сигналов нет'
