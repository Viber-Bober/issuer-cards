"""Core v1: SEC filings + Federal Reserve and ECB press feeds -> hypotheses -> journal -> urgent notice.

Rules only, no language model. A hypothesis = statement, link, deadline, what would refute it.
Advice is one of three words (written in Russian): watch, check or nothing.

Feed terms, read 27.12.2026 (headlines are reproduced unchanged, the source is named):
  Federal Reserve Board: public domain, may be copied, cite the Board. https://www.federalreserve.gov/disclaimer.htm
  ECB: free use, cite the ECB, reproduce accurately. https://www.ecb.europa.eu/home/disclaimer/html/index.en.html
"""
import fcntl
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import app
import cards
import notify
import sec

ROOT = app.ROOT
WINDOW = 14                                    # days, today included
FEEDS = {'ФРС': 'https://www.federalreserve.gov/feeds/press_all.xml',
         'ЕЦБ': 'https://www.ecb.europa.eu/rss/press.html'}
FEED_HOSTS = ('www.federalreserve.gov', 'www.ecb.europa.eu')
SOURCE_NAMES = {'SEC': 'SEC EDGAR', 'ФРС': 'Federal Reserve Board', 'ЕЦБ': 'European Central Bank',
                'чат': 'твое сообщение'}

# 8-K item or late-filing form -> (urgent, advice, days to deadline, statement, refuted if)
SEC_RULES = {
    '1.03': (True, 'проверить', 135, 'объявлено о банкротстве или внешнем управлении; предположение: это подтвердит следующий отчет 10-Q или 10-K',
             'подана поправка 8-K/A, отменяющая сообщение, или следующий 10-Q/10-K банкротства не упоминает'),
    '2.04': (True, 'проверить', 135, 'наступило событие, из-за которого долг могут потребовать раньше срока',
             'компания сообщает об отсрочке (waiver) или в следующем 10-Q/10-K долг не показан как подлежащий досрочной выплате'),
    '4.02': (True, 'проверить', 180, 'на прошлую отчетность нельзя полагаться; предположение: ее исправят',
             'до срока нет исправленных цифр (10-K/A, 10-Q/A или пересчета в новом отчете)'),
    '3.01': (False, 'проверить', 180, 'получено уведомление о нарушении правил биржи; предположение: акциям грозит исключение с торгов',
             'компания сообщает, что нарушение устранено'),
    '4.01': (False, 'проверить', 30, 'сменился аудитор; предположение: были разногласия по учету',
             'в самом 8-K и в письме аудитора разногласий нет'),
    '2.06': (False, 'проверить', 135, 'списана стоимость активов; предположение: это ухудшит прибыль в следующем отчете',
             'в следующем 10-Q/10-K этого списания нет'),
    '2.05': (False, 'следить', 135, 'объявлены расходы на сокращение; предположение: они будут в следующем отчете',
             'в следующем 10-Q/10-K этих расходов нет'),
    '5.02': (False, 'следить', 90, 'изменения в руководстве; предположение: до срока будет еще одно изменение',
             'до срока нет нового 8-K с пунктом 5.02'),
    '1.01': (False, 'следить', 135, 'заключен существенный договор; предположение: следующий отчет расскажет его условия',
             'в следующем 10-Q/10-K о договоре ничего нет'),
    'NT 10-K': (False, 'проверить', 15, 'годовой отчет опаздывает; предположение: не уложатся и в отсрочку',
                'отчет 10-K подан в пределах 15 календарных дней отсрочки'),
    'NT 10-Q': (False, 'проверить', 5, 'квартальный отчет опаздывает; предположение: не уложатся и в отсрочку',
                'отчет 10-Q подан в пределах 5 календарных дней отсрочки'),
}

# (source, pattern in the headline, key, urgent, advice, days, statement, refuted if); first match wins
FEED_RULES = (
    ('ФРС', r'FOMC statement', 'rate', True, 'проверить', 35,
     'объявлено решение по ставке; предположение: в ближайшие 35 дней нового решения не будет',
     'до срока на сайте ФРС выходит еще одно заявление FOMC'),
    ('ЕЦБ', r'^Monetary policy decisions', 'rate', True, 'проверить', 35,
     'объявлено решение по ставке; предположение: в ближайшие 35 дней нового решения не будет',
     'до срока на сайте ЕЦБ выходит еще одно Monetary policy decisions'),
    ('ФРС', r'\bpropos\w*|requests? (public )?comment', 'proposal', False, 'следить', 180,
     'предложено изменить правила; предположение: изменение примут',
     'до срока нет сообщения об окончательном правиле (final rule)'),
    ('ФРС', r'\b(issues?|announces?|adopts?|approves?)( a| the)? final (rule|guidance)|\bfinali[sz]es\b', 'final', False, 'следить', 180,
     'объявлено окончательное правило; предположение: оно вступит в силу без изменений',
     'до срока правило отзывают, откладывают или меняют'),
    ('ЕЦБ', r'macroprudential|financial stability', 'stability', False, 'следить', 180,
     'есть сообщение о финансовой устойчивости; предположение: до срока выйдет еще одно на эту тему',
     'до срока на сайте ЕЦБ такого сообщения нет'),
)


def feed_bytes(name, offline):
    """One feed, straight from its official host. No silent fall back to a saved copy."""
    url = FEEDS[name]
    path = ROOT / 'data' / 'cache' / ('feed_' + urlsplit(url).netloc.replace('.', '_') + '.xml')
    if offline:
        if not path.exists():
            raise RuntimeError('нет сохраненной копии')
        return path.read_bytes()
    with urlopen(Request(url, headers={'User-Agent': 'issuer-cards research client'}), timeout=30) as response:
        final = urlsplit(response.geturl())
        if final.scheme != 'https' or final.netloc not in FEED_HOSTS:
            raise ValueError('лента перенаправила на чужой адрес')
        data = response.read(2_000_001)
    if len(data) > 2_000_000 or b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        raise ValueError('лента отклонена: слишком большая или с DTD')
    ET.fromstring(data)                        # only a readable feed replaces the saved copy
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def feed_items(name, data):
    items = []
    for node in ET.fromstring(data).iter('item'):
        title = ' '.join((node.findtext('title') or '').split())
        link = (node.findtext('link') or '').strip()
        try:
            day = parsedate_to_datetime(node.findtext('pubDate').strip()).date()
        except (AttributeError, TypeError, ValueError):
            continue
        if title and link.startswith('https://'):
            items.append(dict(source=name, who=name, title=title, link=link, day=day))
    if not items:
        raise ValueError('в ленте нет ни одной записи с датой: формат изменился?')
    return items


def sec_items(who, offline):
    cik = cards.to_cik(who)
    subs = sec.jget(sec.submissions_url(cik), refresh=not offline)
    name = (subs.get('tickers') or [subs.get('name', cik)])[0]
    r = subs['filings']['recent']
    for i, form in enumerate(r['form']):
        if form not in ('8-K', 'NT 10-K', 'NT 10-Q'):
            continue
        codes = re.findall(r'\d\.\d\d', r['items'][i]) if form == '8-K' else [form]
        link = sec.archive(cik, r['accessionNumber'][i]) + r['primaryDocument'][i]
        yield dict(source='SEC', who=name, title=f"{form} {', '.join(codes) if form == '8-K' else ''}".strip(),
                   link=link, day=date.fromisoformat(r['filingDate'][i]), codes=codes)


def match(item):
    if item['source'] == 'SEC':
        return [(code, *SEC_RULES[code]) for code in item['codes'] if code in SEC_RULES]
    for source, pattern, key, *rest in FEED_RULES:
        if source == item['source'] and re.search(pattern, item['title'], re.I):
            return [(key, *rest)]
    return []


def hypothesis(item, key, urgent, advice, days, statement, refuted_if, today):
    mark = hashlib.sha256(f"{item['link']}|{key}".encode()).hexdigest()[:8]
    return dict(event='hypothesis', id='H-' + mark, source=item['source'], who=item['who'], title=item['title'],
                statement=f"{item['who']}: {statement}", link=item['link'], published=item['day'].isoformat(),
                deadline=(item['day'] + timedelta(days=days)).isoformat(), refuted_if=refuted_if,
                advice=advice, urgent=urgent, author='rules', created=today.isoformat())


def journal_path():
    return ROOT / 'data' / 'journal.jsonl'


def read_journal():
    path = journal_path()
    if not path.exists():
        return {}, {}
    known, notified = {}, {}
    for line in path.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue                           # a line cut off by a crash
        if row.get('event') == 'hypothesis':
            known.setdefault(row['id'], row)
        elif row.get('event') == 'notified':
            notified.update(dict.fromkeys(row['ids'], row['how']))
    return known, notified


def write(rows):
    path = journal_path()
    with path.open('a', encoding='utf-8') as f:
        for row in rows:
            row = dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'), **row)
            f.write(json.dumps(row, ensure_ascii=False) + '\n')


def write_once(h):
    """One hypothesis from outside the watch run; the same one is not written twice."""
    journal_path().parent.mkdir(exist_ok=True)
    with journal_path().with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if h['id'] not in read_journal()[0]:
            write([h])


def block(h):
    head = 'СРОЧНО' if h['urgent'] else 'Обычная'
    return (f"{head} [{h['advice']}] {h['id']}\n"
            f"  Источник: {SOURCE_NAMES[h['source']]}, {h['published']}: {h['title']}\n"
            f"  Утверждение: {h['statement']}\n"
            f"  Ссылка: {h['link']}\n"
            f"  Срок: {h['deadline']}\n"
            f"  Опровергнуто, если: {h['refuted_if']}")


def messages(rows, limit=3900):
    """Urgent hypotheses packed into as few notices as fit Telegram."""
    head, tail = 'СРОЧНО: проверить (правила, без модели)', 'Не инвестиционный совет.'
    packed, ids, parts = [], [], []
    for h in rows:
        text = block(h)[:limit - len(head) - len(tail) - 4]
        if parts and len('\n\n'.join([head, *parts, text, tail])) > limit:
            packed.append((ids, '\n\n'.join([head, *parts, tail])))
            ids, parts = [], []
        ids.append(h['id'])
        parts.append(text)
    if parts:
        packed.append((ids, '\n\n'.join([head, *parts, tail])))
    return packed


def signal(known, notified, sources=None):
    """Sends each urgent hypothesis once. Returns one line for the screen."""
    waiting = [h for h in known.values()
               if h['urgent'] and h['id'] not in notified and (not sources or h['source'] in sources)]
    if not waiting:
        return 'Срочный сигнал: нового срочного нет, повторно ничего не отправлено.'
    lines = []
    for ids, text in messages(waiting):
        try:
            sent = notify.send(text)['sent']
            how = 'отправлено в Telegram' if sent else 'Telegram не настроен: записано в out/outbox.txt и в очередь'
        except RuntimeError:
            how = 'Telegram не принял: оставлено в очереди'
        except OSError as error:
            lines.append(f'Срочный сигнал НЕ сохранен ({error}); будет повтор при следующем запуске.')
            continue
        write([dict(event='notified', ids=ids, how=how)])
        lines.append(f'Срочный сигнал ({len(ids)}): {how}.')
    return '\n'.join(lines)


def run(firms=(), offline=False, today=None, urgent=None):
    """Returns the exit status: 1 when any source could not be read."""
    today = today or date.fromisoformat(cards.today())
    start = today - timedelta(days=WINDOW - 1)
    firms = list(firms) or json.loads((ROOT / 'watchlist.json').read_text())
    items, failed, firms_ok, feeds_ok = [], [], 0, []
    for firm in firms:
        try:
            items += list(sec_items(firm, offline))
            firms_ok += 1
        except (KeyError, ValueError, RuntimeError, OSError) as error:
            failed.append(f'SEC, {firm}: {error}')
    for name in FEEDS:
        try:
            items += feed_items(name, feed_bytes(name, offline))
            feeds_ok.append(name)
        except (ValueError, RuntimeError, OSError, ET.ParseError) as error:
            failed.append(f'{SOURCE_NAMES[name]}: {type(error).__name__}: {error}')
    items = [i for i in items if start <= i['day'] <= today]

    found, nothing = {}, []
    for item in items:
        rules = match(item)
        if not rules:
            nothing.append(item)
        for rule in rules:
            h = hypothesis(item, *rule, today=today)
            found[h['id']] = h

    print(f'Период: {start} - {today}' + (' (без сети, сохраненные копии: могли устареть)' if offline else ''))
    print(f"Прочитано: SEC {firms_ok} из {len(firms)} компаний; ленты: {', '.join(feeds_ok) or 'ни одной'}")
    print('Модель: не использовалась, гипотезы составлены правилами.')
    for line in failed:
        print('ОШИБКА, источник не прочитан -', line)

    journal_path().parent.mkdir(exist_ok=True)
    with journal_path().with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        known, notified = read_journal()
        new = [h for key, h in found.items() if key not in known]
        write(new)
        write([dict(event='run', period=[str(start), str(today)], firms_read=firms_ok, feeds_read=feeds_ok,
                    failed=failed, new=len(new), nothing=len(nothing), model=None, offline=offline)])
        known.update({h['id']: h for h in new})
        if not firms_ok and not feeds_ok:
            print('Ничего не проверено: ни один источник не доступен. Это не значит, что новостей нет.')
            return 1
        for h in sorted(new, key=lambda h: (not h['urgent'], h['advice'] != 'проверить', h['published'])):
            print('\n' + block(h))
        if nothing:
            print(f'\n[ничего] записей без правила: {len(nothing)}')
            for item in sorted(nothing, key=lambda i: i['day'], reverse=True):
                print(f"  {item['day']} {item['who']}: {item['title']} {item['link']}")
        print(f'\nНовых гипотез: {len(new)}; уже были в журнале: {len(found) - len(new)}.')
        if not offline:
            notify.flush()                     # what an earlier run could not deliver
        print(signal(known, notified, urgent))
    print('Не инвестиционный совет.')
    return 1 if failed else 0


def show(today=None):
    today = today or date.fromisoformat(cards.today())
    known, notified = read_journal()
    if not known:
        print('Журнал пуст: гипотез еще нет. Запустите: python3 invest.py watch')
        return 0
    for h in sorted(known.values(), key=lambda h: h['deadline']):
        state = 'срок прошел: проверить по ссылке' if h['deadline'] < today.isoformat() else 'открыта'
        print('\n' + block(h))
        print(f'  Состояние: {state}' + (f"; сигнал: {notified[h['id']]}" if h['id'] in notified else ''))
    print(f'\nВсего гипотез: {len(known)}. Файл: {journal_path()}')
    return 0
