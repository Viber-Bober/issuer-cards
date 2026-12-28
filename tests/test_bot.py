import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stdout
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import bot
import company
import hypotheses
import market
import summary

ENV = dict(TELEGRAM_TOKEN='000:fake', TELEGRAM_CHAT_ID='42')
CARD = dict(rule='S3', flags=['Ohlson O'], name='Example Co', data_date='2026-12-27', altman_z2=2.0, ohlson_p=0.7,
            zmijewski_p=None, equity_usd=-5_000_000, result='S3: risk flag present (Ohlson O). Needs a closer look.', latest_report=None,
            indicators={k: dict(value=v, note='2025-12-31') for k, v in (
                ("Altman Z''", '2.00'), ('Ohlson O', '0.85, p = 0.70'), ('Zmijewski X', None), ('Equity', 'USD -5 million'),
                ('Operating cash flow', 'USD 9 million'), ('Share buybacks', None))})
FIRM = dict(ticker='EXM', cik='0000000001', card=CARD, filings=[], events=[], subs={}, d={}, revenue=0.05, cash=-0.1)
PASSAGE = dict(id='P1', place='10-K, Item 7', link='https://e', text='We owe $500 million due in 2029.')


class FakeTelegram(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        body = dict(photo=raw) if self.path.endswith('/sendPhoto') else json.loads(raw)
        code, result = 200, True
        if self.path.endswith('/getUpdates'):
            if not self.server.batches:
                code = 409                                    # ends the loop of the bot
            else:
                result = self.server.batches.pop(0)
        else:
            self.server.sent.append(body)
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(dict(ok=code == 200, result=result)).encode())


def update(number, chat, text, age=0, kind='private'):
    return dict(update_id=number, message=dict(chat=dict(id=chat, type=kind), text=text, date=time.time() - age))


class Chat(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(('127.0.0.1', 0), FakeTelegram)
        self.server.batches, self.server.sent = [], []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        temp = tempfile.TemporaryDirectory()                  # the list, the journal and the state
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        shutil.copytree(bot.ROOT / 'prompts', self.root / 'prompts')
        for target in (patch.dict(os.environ, TELEGRAM_BASE_URL=f'http://127.0.0.1:{self.server.server_port}'),
                       patch.object(bot, 'ROOT', self.root),
                       patch.object(summary, 'ROOT', self.root),
                       patch.object(hypotheses, 'ROOT', self.root),
                       patch.object(bot, 'firm', return_value=FIRM),
                       patch.object(bot.cards, 'tickers', return_value={'EXM': '1'}),
                       patch.object(bot, 'passages', return_value=[PASSAGE]),
                       patch.object(hypotheses, 'run', return_value=0),
                       patch.object(market, 'price_key', return_value='')):   # never the real key
            target.start()
            self.addCleanup(target.stop)

    def talk(self, *updates, model=None):
        def down(prompt):
            raise bot.ModelDown('Codex на этом компьютере не найден')
        self.server.batches = [list(updates)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(bot.serve(ENV, model or down), 1)
        return [m.get('text', '<photo>') for m in self.server.sent]

    def test_only_the_owner_is_answered(self):
        sent = self.talk(update(1, 7, 'EXM'), update(2, 42, 'EXM', kind='group'), update(3, 42, 'EXM', age=3600))
        self.assertEqual(sent, [])

    def test_ticker_gets_a_short_card_and_details_on_request(self):
        short, long = self.talk(update(1, 42, 'exm'), update(2, 42, 'подробнее'))
        self.assertTrue(short.startswith('Example Co (EXM), отрасль не указана: проверить.'))
        self.assertIn('долгов и обязательств у нее больше', short)
        self.assertIn('продажи выросли на 5%', short)
        self.assertIn('деньги от самой работы упали на 10%', short)
        self.assertLessEqual(len(short.splitlines()), 5)
        self.assertIn('тревога ниже 1.1', long)
        self.assertEqual(self.server.sent[0]['chat_id'], '42')

    def same_word_everywhere(self, firm, word):
        def model(prompt):
            if 'last_ticker' in prompt:
                return dict(action='question', ticker='EXM')
            return dict(answer=[dict(text='Долг 500 миллионов, срок 2029.', ids=['P1'],
                                     quote='We owe $500 million due in 2029.')])
        with patch.object(bot, 'firm', return_value=firm):
            short, long, reply = self.talk(update(1, 42, 'EXM'), update(2, 42, 'подробнее'),
                                           update(3, 42, 'что с долгом?'), model=model)
        self.assertTrue(short.startswith(f'Example Co (EXM), отрасль не указана: {word}.'), short)
        self.assertIn(f'Совет: {word}', long)
        self.assertIn(f'Совет программы: {word}', reply)

    def test_old_debt_gives_one_word_in_card_details_and_answer(self):
        self.same_word_everywhere(dict(FIRM, history=dict(since=2024, years=3, note='')), 'следить')

    def test_a_sharp_price_move_gives_one_word_in_card_details_and_answer(self):
        big = dict(window='неделю', move=-0.08, market=None, since=date(2026, 12, 17))
        calm = dict(FIRM, card=dict(CARD, rule='S4', flags=[], equity_usd=5))
        with patch.object(bot, 'price_view', return_value=(big, 'Акция за неделю подешевела на 8%.', '')):
            self.same_word_everywhere(calm, 'следить')

    def test_asking_in_words_without_a_model_shows_the_card(self):
        sent, = self.talk(update(1, 42, 'напиши мне EXM'))
        self.assertIn('(EXM)', sent)
        self.assertNotIn('Модель недоступна', sent)

    def test_the_list_changes_only_after_yes(self):
        sent = self.talk(update(1, 42, '+EXM'), update(2, 42, 'портфель'), update(3, 42, 'да'),
                         update(4, 42, '+EXM'), update(5, 42, 'да'), update(6, 42, '+EXM'),
                         update(7, 42, '-EXM'), update(8, 42, 'да!'), update(9, 42, '+ZZZZ'))
        self.assertEqual(sent[0], 'Добавить EXM? Напиши «да».')
        self.assertNotIn('EXM', sent[1])                      # not confirmed: nothing changed
        self.assertEqual(sent[2], 'Нечего подтверждать.')     # only the very next message confirms
        self.assertIn('Добавил EXM', sent[4])
        self.assertEqual(sent[5], 'EXM уже в портфеле.')
        self.assertIn('Убрал EXM', sent[7])
        self.assertIn('SEC не знает тикера ZZZZ', sent[8])
        self.assertEqual(bot.portfolio(), list(bot.PORTFOLIO))

    def test_free_words_go_through_the_model_and_the_list_of_actions(self):
        answers = [dict(action='add', ticker='exm'),
                   dict(action='hypothesis', ticker='EXM', statement='долг вырастет', days=30,
                        refuted_if='долг в отчете не вырос'),
                   dict(action='rm -rf', ticker='EXM'),
                   dict(action='hypothesis', ticker='EXM', statement='стоит купить акции', days=30,
                        refuted_if='цена не выросла')]
        sent = self.talk(update(1, 42, 'добавь экзампл'), update(2, 42, 'поставь гипотезу про долг'),
                         update(3, 42, 'сделай что-нибудь'), update(4, 42, 'запиши что ее надо брать'),
                         update(5, 42, 'гипотезы'), model=lambda prompt: answers.pop(0))
        self.assertIn('Напиши «да»', sent[0])
        self.assertIn('Записал H-', sent[1])
        self.assertIn('Не понял', sent[2])
        self.assertIn('не записываю', sent[3])
        self.assertIn('EXM: долг вырастет', sent[4])
        self.assertNotIn('купить', sent[4])

    def test_buy_or_sell_gets_a_plain_refusal_and_the_card(self):
        sent, = self.talk(update(1, 42, 'стоит ли купить EXM?'), model=lambda prompt: dict(action='none', ticker='EXM'))
        self.assertTrue(sent.startswith('Советов купить или продать не даю.'))
        self.assertIn('(EXM)', sent)

    def test_a_copy_that_cannot_be_written_does_not_stop_the_summary(self):
        (self.root / 'file').write_text('x')
        data = dict(today=date(2026, 12, 27), firms=[], failed=[], indicators=[], news=[], feeds_failed=[],
                    has_key=False, price_error='')
        with redirect_stdout(io.StringIO()):
            written = summary.copilot_file(data, [], str(self.root / 'file' / 'copy.md'))
        self.assertEqual(written, [self.root / 'data' / 'copilot' / 'portfolio.md'])

    def test_a_synced_folder_also_gets_a_word_copy(self):
        (self.root / 'sync').mkdir()
        data = dict(today=date(2026, 12, 27), firms=[], failed=[], indicators=[], news=[], feeds_failed=[],
                    has_key=False, price_error='')
        written = summary.copilot_file(data, [('EXM', 'a < b & c')], str(self.root / 'sync'))
        self.assertEqual([p.name for p in written], ['portfolio.md', 'portfolio.md', 'portfolio.docx'])
        with zipfile.ZipFile(written[2]) as archive:
            body = ET.fromstring(archive.read('word/document.xml'))
            for name in archive.namelist():
                ET.fromstring(archive.read(name))
        self.assertIn('a < b & c', ''.join(body.itertext()))

    def test_a_picture_that_does_not_go_out_does_not_send_the_text_twice(self):
        env = dict(TELEGRAM_TOKEN='fake', TELEGRAM_CHAT_ID='1')
        with patch.object(bot, 'daily_summary', return_value=('text', self.root / 'p.png')), \
                patch.object(bot, 'post') as post, patch.object(bot, 'mark_sent') as sent, \
                patch.object(bot.notify, 'photo', side_effect=RuntimeError('down')), redirect_stdout(io.StringIO()):
            self.assertEqual(bot.push(env), 0)
        post.assert_called_once()
        sent.assert_called_once()

    def test_question_without_a_model_says_so_and_sends_the_short_card(self):
        sent, = self.talk(update(1, 42, 'EXM что с долгом?'))
        self.assertIn('Модель недоступна', sent)
        self.assertIn('(EXM), отрасль не указана: проверить', sent)
        self.assertLessEqual(len(sent.splitlines()), 6)

    def test_model_sentences_need_a_real_quote_and_no_advice(self):
        def model(prompt):
            if 'last_ticker' in prompt:
                return dict(action='question', ticker='EXM')
            return dict(answer=[
                dict(text='Долг 500 миллионов, срок 2029.', ids=['P1'], quote='We owe $500 million due in 2029.'),
                dict(text='Долг 900.', ids=['P1'], quote='We owe $500 million'),
                dict(text='Срок 2031.', ids=['P1'], quote='We owe $500 million'),
                dict(text='Компания выдумала.', ids=['P1'], quote='not in the report'),
                dict(text='Стоит купить сейчас.', ids=['P1'], quote='We owe $500 million')])
        short, long = self.talk(update(1, 42, 'что с долгом?'), update(2, 42, 'подробнее'), model=model)
        self.assertIn('Долг 500 миллионов', short)
        self.assertNotIn('«We owe', short)
        self.assertIn('«We owe $500 million due in 2029.»', long)
        for bad in ('900', '2031', 'выдумала', 'купить'):
            self.assertNotIn(bad, short + long)
        self.assertIn('Совет программы: проверить', short)

    def test_summary_is_a_short_text_and_a_picture(self):
        def render(data):
            (self.root / 'summary.png').write_bytes(b'\x89PNG fake')
            return self.root / 'summary.png'
        data = dict(today=date(2026, 12, 27), firms=[], failed=[], indicators=[], news=[], feeds_failed=[],
                    has_key=False, price_error='')
        with patch.object(summary, 'collect', return_value=data), patch.object(summary, 'render', render):
            sent = self.talk(update(1, 42, 'сводка'))
        self.assertEqual(sent[1], '<photo>')
        self.assertIn('Сводка 27.12', sent[0])
        self.assertIn('Что делать: ничего', sent[0])
        self.assertIn(b'\x89PNG fake', self.server.sent[1]['photo'])

    def test_one_day_chain_runs_every_step_once(self):
        steps = []
        data = dict(today=date(2026, 12, 27), firms=[], failed=[], indicators=[], news=[], feeds_failed=[],
                    has_key=False, price_error='')
        with patch.object(summary, 'collect', side_effect=lambda *a, **k: steps.append('cards') or data), \
             patch.object(hypotheses, 'run', side_effect=lambda held, **how: steps.append('watch') or 1), \
             patch.object(summary, 'copilot_file', side_effect=lambda *a: steps.append('file')), \
             patch.object(summary, 'render', side_effect=lambda d: steps.append('picture')):
            text, picture = bot.daily_summary()
        self.assertEqual(steps, ['cards', 'watch', 'file', 'picture'])
        self.assertIsNone(picture)
        self.assertIn('Часть источников не прочиталась', text)
        self.assertIn('Картинка не построена', text.splitlines()[-1])

    def test_file_for_the_assistant(self):
        figure = dict(value='2.00', note='2025-12-31')
        card = dict(CARD, indicators={k: figure for k in CARD['indicators']})
        with patch.object(summary.market, 'indicators', return_value=[('Ставка', '%', [('2026-12-24', 4.5)], '')]), \
             patch.object(summary, 'news', return_value=([], [])), \
             patch.object(summary.market, 'price_key', return_value=''), \
             patch.object(bot, 'firm', return_value=dict(FIRM, card=card)), \
             patch.object(bot, 'portfolio', return_value=['EXM']):
            paths = bot.copilot(str(self.root / 'copy.md'))
        text = paths[0].read_text(encoding='utf-8')
        self.assertEqual(text, paths[1].read_text(encoding='utf-8'))
        self.assertEqual(paths[0], self.root / 'data' / 'copilot' / 'portfolio.md')
        for part in ('Чего в файле нет: цен акций', '## Example Co (EXM)', 'Сигнал: проверить', 'Причина: долгов',
                     '(на 2025-12-31)', 'https://www.sec.gov/'):
            self.assertIn(part, text)
        self.assertLess(len(text), 8000)
        self.assertFalse((self.root / 'data' / 'summary_state.json').exists())

    def test_a_failure_does_not_stop_the_chat(self):
        with patch.object(bot, 'firm', side_effect=RuntimeError('SEC answered 503')):
            sent = self.talk(update(1, 42, 'EXM'), update(2, 42, '/help'))
        self.assertIn('Не получилось', sent[0])
        self.assertIn('следить / проверить / ничего', sent[1])

    def test_long_text_is_split(self):
        parts = bot.split(('x' * 100 + '\n') * 100)
        self.assertTrue(len(parts) > 1 and all(len(p) <= 3900 for p in parts))


def row(ticker, word, why, **more):
    name, business = company.profile(ticker)
    return dict(dict(ticker=ticker, cik='1', word=word, why=why, revenue=0.1, cash=0.1, price=None, close=None,
                     big=None, notable=None, moves=[], cause='',
                     price_day=None, name=name, business=business, report=None, flags=[], docs=[], filings=[],
                     figures={k: dict(value=None, note='') for k in ('Equity', 'Operating cash flow')}), **more)


def day_data(today, firms):
    rate = [(date(2026, 11, 20), 4.9)] * 22 + [(date(2026, 12, 24), 5.04)]
    return dict(today=today, firms=firms, failed=[], news=[], feeds_failed=[], has_key=True, price_error='',
                indicators=[('Ставка США на 10 лет', '%', rate, ''),
                            ('Евро в долларах (ЕЦБ)', '$', [(date(2026, 12, 24), 1.07)], '')])


class Words(unittest.TestCase):
    AGREEMENT = ('Item 1.01. Revolving Credit Agreement. A $1.0 billion revolving credit facility '
                 'that matures on December 15, 2031.')

    def firms(self):
        doc = dict(day='2026-12-15', link='https://e/8k', codes=['1.01', '1.02', '2.03', '9.01'])
        big = dict(window='месяц', move=0.12, market=0.02, since=date(2026, 11, 24))
        small = dict(window='месяц', move=-0.06, market=0.02, since=date(2026, 11, 24))
        return [row('DTM', 'следить', '15.12 запасной кредит; сколько из него взяли, покажет следующий отчет', docs=[doc]),
                row('RPM', 'ничего', 'тревожных новостей и сигналов нет', price=-0.06, notable=small),
                row('FICO', 'следить', 'долгов больше, чем имущества, так уже с 2021 года: выкуп акций'),
                row('MSM', 'следить', company.move_words(big), price=0.12, big=big,
                    cause='Причину в отчетах компании не нашел.'),
                row('SCCO', 'ничего', 'тревог нет')]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for target in (patch.object(summary, 'ROOT', Path(temp.name)),
                       patch.object(company, 'text_of', return_value=self.AGREEMENT)):
            target.start()
            self.addCleanup(target.stop)

    def test_one_screen_only_what_is_not_calm(self):
        data = day_data(date(2026, 12, 27), self.firms())
        text = summary.text(data, summary.happened(data, summary.since(data)))
        self.assertLess(len(text), 900)
        for part in ('Резко подорожала акция MSC Industrial. Тревог не нашел, причина движения неясна.',
                     'DT Midstream, следить: 15.12 заменила запасной кредит новым до 1 млрд долларов, не тревога. '
                     'Сколько из него взяли, покажет следующий отчет.',
                     'Fair Isaac, следить: долгов больше, чем имущества, так уже с 2021 года.',
                     'MSC Industrial, следить: акция за месяц подорожала на 12%, весь рынок +2%. Причину',
                     'Спокойно: RPM International (заметно: -6% за месяц, весь рынок +2%), Southern Copper.',
                     'пришли мне MSM', 'Фон: брать'):
            self.assertIn(part, text)
        self.assertEqual(text.count('DT Midstream'), 1)                 # one paragraph per company
        for file_name in ('.py', '.md', '.json', '.env', 'out/'):
            self.assertNotIn(file_name, text)
        later = day_data(date(2026, 12, 28), self.firms())
        self.assertEqual(summary.happened(later, summary.since(later)), [])

    def test_thresholds_splits_and_old_debt(self):
        def points(last, sessions, count=30):
            rows = [(date(2026, 11, 1) + timedelta(days=i), 100.0) for i in range(count)]
            return rows[:-sessions] + [(day, last) for day, _ in rows[-sessions:]]

        self.assertEqual(market.movement(points(104.0, 1))['big']['window'], 'день')
        self.assertIsNone(market.movement(points(103.0, 1))['big'])
        self.assertEqual(market.movement(points(107.0, 5))['big']['window'], 'неделю')
        self.assertEqual(market.movement(points(112.0, 15))['big']['window'], 'месяц')
        calm = market.movement(points(106.0, 15), points(101.0, 15))
        self.assertIsNone(calm['big'])
        self.assertAlmostEqual(calm['notable']['market'], 0.01)
        self.assertEqual(market.movement(points(90.3, 15))['big']['window'], 'месяц')   # shown as 10%
        self.assertIsNotNone(market.movement(points(95.4, 15))['notable'])              # shown as 5%
        self.assertIsNone(market.movement(points(95.6, 15))['notable'])                 # shown as 4%
        halved = points(50.0, 5)                                  # a 2 for 1 split, not a fall
        self.assertIsNone(market.movement(halved, share_splits=[(halved[-5][0], 2.0)])['big'])
        big = dict(window='неделю', move=-0.08, market=None, since=date(2026, 12, 17))
        card = dict(CARD, rule='S4', flags=[], equity_usd=5)
        self.assertEqual(company.advice(card, [], None, big), ('следить', 'акция за неделю подешевела на 8%'))
        years = {f'{y}-09-30': v for y, v in ((2020, 5), (2024, -10), (2025, -20), (2026, -45))}
        source = dict(facts={'us-gaap': dict(StockholdersEquity=dict(units=dict(USD=[
            dict(form='10-K', end=end, val=v) for end, v in years.items()])))})
        past = company.history(source)
        self.assertEqual((past['since'], past['years']), (2024, 3))
        self.assertIn('вдвое', past['note'])
        word, why = company.advice(CARD, [], past)
        self.assertEqual(word, 'следить')
        self.assertIn('так уже с 2024 года', why)
        self.assertEqual(company.advice(CARD, [], dict(past, years=1))[0], 'проверить')

    def test_picture_has_names_and_meaning(self):
        source = summary.page(day_data(date(2026, 12, 27), self.firms()))[0]
        for part in ('DT Midstream', 'газопроводы', 'Что это значит', 'Alpha Vantage'):
            self.assertIn(part, source)
        self.assertNotIn('Выручка', source)

    def test_prices_are_asked_once_a_day(self):
        answer = json.dumps({'Time Series (Daily)': {f'2026-11-{d:02d}': {'4. close': str(100 + d)}
                                                     for d in range(1, 29)}}).encode()
        with patch.object(market, 'ROOT', summary.ROOT), patch.object(market, 'fetch', return_value=answer) as fetch:
            first = market.prices('EXM', 'key', date(2026, 12, 27), pause=0)
            self.assertEqual(market.prices('EXM', 'key', date(2026, 12, 27), pause=0), first)
        self.assertEqual(fetch.call_count, 1)
        self.assertAlmostEqual(market.moved(first), 128 / 107 - 1)


if __name__ == '__main__':
    unittest.main()
