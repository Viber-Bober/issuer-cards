"""Offline tests: no network, no saved SEC files needed (small made-up inputs and the reused fixture)."""
import json
import os
import sqlite3
import tempfile
import io
import unittest
from unittest.mock import Mock
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError


import app
import sec
import cards
import screen
import textsearch
import service
import notify

FIXTURE = json.loads((app.ROOT / 'tests' / 'fixtures' / 'facts.json').read_text())
FILING = """<html><body>
<div>Item 1. Business</div><p>We sell made-up goods in many made-up places across the country, and our customers
are households that buy them for daily use in their homes and gardens every single week of the year.</p>
<div>Item 1A. Risk Factors</div><p>Our vendors could demand shorter payment terms if our credit rating falls, which
would reduce our liquidity and could harm the business in a material and lasting way for several years to come.</p>
<p>Severe weather may close some of our stores for days and lower sales during the holiday season in affected areas.</p>
<div>Item 2. Properties</div><p>None.</p></body></html>"""


class Loader(unittest.TestCase):
    def setUp(self):
        cache = patch('sec.cache', return_value=app.ROOT / 'tests' / 'absent')
        cache.start()
        self.addCleanup(cache.stop)
        sec.blocked.clear()
        self.addCleanup(sec.blocked.clear)

    def test_only_sec_hosts(self):
        for url in ('https://example.com/x', 'http://data.sec.gov/x', 'https://data.sec.gov.evil.example/x'):
            with self.assertRaises(ValueError):
                sec.get(url)

    def test_slower_than_four_requests_a_second(self):
        self.assertGreaterEqual(sec.MIN_INTERVAL, 0.25)

    def test_filing_site_needs_a_contact(self):
        with patch.dict(os.environ, {'FILING_UA': ''}), patch.object(sec, 'agent', return_value=sec.DEFAULT_AGENT), \
                patch('sec.urlopen', side_effect=AssertionError('network')):
            with self.assertRaises(RuntimeError):
                sec.get('https://www.sec.gov/Archives/not-saved.htm')

    def test_refusal_stops_the_host(self):
        refusal = HTTPError('u', 403, 'no', {}, None)
        with patch('sec.agent', return_value='test'), patch('sec.urlopen', side_effect=refusal) as call:
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    sec.get('https://data.sec.gov/not-saved.json')
        self.assertEqual(call.call_count, 1)


class Cards(unittest.TestCase):
    def card(self, cutoff):
        subs = dict(cik='886158', name='Fixture Co', sic='5700', tickers=['BBBY'],
                    filings=dict(recent=dict(form=[], filingDate=[], items=[], accessionNumber=[],
                                             reportDate=[], primaryDocument=[])))
        d = cards.build_dossier('0000886158', json.loads(json.dumps(FIXTURE)), subs, cutoff, context=False)
        return d, cards.make_card(d, subs, cutoff, 0.025)

    def test_rules_from_filed_figures(self):
        d, card = self.card('2023-07-01')
        self.assertEqual(card['rule'], 'S3')
        self.assertIn("Altman Z''", card['flags'])
        text = cards.card_text(d, card)
        self.assertIn('Illustrative rules, not an approval', text)

    def test_nothing_filed_later_is_used(self):
        _, card = self.card('2022-04-21')
        self.assertLess(card['indicators']['Equity']['note'][:10], '2022-04-21')

    def test_derived_gross_profit(self):
        row = dict(start='2025-01-01', end='2025-12-31', accn='a', filed='2026-02-01', form='10-K')
        source = dict(facts={'us-gaap': {'Revenues': {'units': {'USD': [dict(row, val=100)]}},
                                         'CostOfRevenue': {'units': {'USD': [dict(row, val=60)]}}}})
        cards.derive(source)
        self.assertEqual(source['facts']['us-gaap']['DerivedGrossProfit']['units']['USD'][0]['val'], 40)


    def test_derived_only_by_definition_and_only_where_nothing_is_filed(self):
        year = dict(start='2025-01-01', end='2025-12-31', accn='a', filed='2026-02-01', form='10-K')
        day = dict(end='2025-12-31', accn='a', filed='2026-02-01', form='10-K')

        def one(row, val, unit='USD'):
            return {'units': {unit: [dict(row, val=val)]}}

        gaap = {'SellingAndMarketingExpense': one(year, 40), 'GeneralAndAdministrativeExpense': one(year, 27),
                'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest': one(day, 500),
                'CommonStockSharesIssued': one(day, 100, 'shares'), 'TreasuryStockCommonShares': one(day, 10, 'shares'),
                'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations': one(year, -28),
                'CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations': one(year, -7)}
        cards.derive(dict(facts={'us-gaap': gaap}))
        self.assertEqual(gaap['DerivedSellingGeneralAndAdministrativeExpense']['units']['USD'][0]['val'], 67)
        self.assertEqual(gaap['DerivedNetCashProvidedByUsedInOperatingActivities']['units']['USD'][0]['val'], -35)
        self.assertEqual(gaap['DerivedStockholdersEquity']['units']['USD'][0]['val'], 500)
        self.assertEqual(gaap['CommonStockSharesOutstanding']['units']['shares'][0]['val'], 90)

        only_general = {'GeneralAndAdministrativeExpense': one(year, 27),
                        'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest': one(day, 500),
                        'MinorityInterest': one(day, 20), 'CommonStockSharesIssued': one(day, 100, 'shares')}
        cards.derive(dict(facts={'us-gaap': only_general}))
        self.assertEqual([t for t in only_general if t.startswith('Derived')], [])
        self.assertNotIn('CommonStockSharesOutstanding', only_general)


class Codex(unittest.TestCase):
    def test_codex_inside_the_app_is_found_and_a_missing_one_is_named(self):
        import invest
        with tempfile.TemporaryDirectory() as folder:
            tool = Path(folder) / 'codex'
            tool.write_text('#!/bin/sh\n')
            tool.chmod(0o755)
            with patch.dict(os.environ, {'PATH': ''}), patch.object(invest, 'CODEX_IN_APP', folder):
                invest.find_codex()
                self.assertEqual(os.environ['PATH'], os.pathsep + folder)
            with patch.dict(os.environ, {'PATH': ''}), patch.object(invest, 'CODEX_IN_APP', folder + '/none'):
                with self.assertRaises(SystemExit):
                    invest.find_codex()


def fake_year(flag_falls):
    """10 firms; firms 0 and 1 earn far more than their free cash flow."""
    year = dict(ni={}, ocf={}, capex={}, assets={}, excluded={99})
    for c in range(10):
        year['ni'][c] = (10, f'F{c}')
        year['ocf'][c] = (0 if c < 2 else 10, '')
        year['capex'][c] = (0, '')
        year['assets'][c] = (2e8, '')
    year['ni'][99], year['assets'][99] = (10, 'Bank'), (1e12, '')
    return year


class Screen(unittest.TestCase):
    def test_flags_the_top_fifth_and_follows_it(self):
        first, second = fake_year(True), fake_year(True)
        for c in (0, 1, 2):
            second['ni'][c] = (5, f'F{c}')
        result = screen.evaluate({2024: first, 2025: second})
        self.assertEqual(result['history']['flagged_fell'], 1.0)
        self.assertEqual(result['history']['rest_fell'], 1 / 8)
        self.assertEqual({f['cik'] for f in result['current']['firms']}, {0, 1})

    def test_rule_file_cannot_be_changed_quietly(self):
        self.assertIn('flag', screen.check_rule())


class Search(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with patch.object(textsearch, 'INDEX', Path(self.tmp.name) / 's.sqlite'):
            self.db = textsearch.connect()
        self.addCleanup(self.db.close)
        textsearch.add(self.db, 'FAKE', '10-K', '2026-03-01', 'https://www.sec.gov/fake.htm', FILING)

    def test_passage_has_a_place_and_a_link(self):
        hit = textsearch.search(self.db, 'https://www.sec.gov/fake.htm', 'Can vendors tighten payment terms?')[0]
        self.assertEqual(hit['section'], '1A')
        self.assertIn('Item 1A. Risk Factors, paragraphs', hit['place'])
        self.assertTrue(hit['link'].startswith('https://www.sec.gov/fake.htm#:~:text='))

    def test_answer_is_accepted_only_with_an_exact_quote(self):
        hits = textsearch.search(self.db, 'https://www.sec.gov/fake.htm', 'vendors payment terms')
        pid = hits[0]['id']
        answer = dict(answer=[
            dict(text='Vendors could ask for shorter terms.', ids=[pid], quote='Our vendors could demand shorter payment terms'),
            dict(text='Vendors stopped shipping.', ids=[pid], quote='Vendors stopped shipping'),
            dict(text='Liquidity is 500 million.', ids=[pid], quote='reduce our liquidity'),
            dict(text='Sell the shares now.', ids=[pid], quote='reduce our liquidity'),
            dict(text='No source.', ids=['FAKE-9-999'], quote='x')])
        kept, rejected = textsearch.verify_answer(answer, hits, '2026-12-27')
        self.assertEqual([k['text'] for k in kept], ['Vendors could ask for shorter terms.'])
        self.assertEqual(len(rejected), 4)

    def test_each_question_gets_its_own_answer_file(self):
        seen = []

        def fake(model, step, data):
            seen.append(str(model.prefix))
            return dict(answer=[])
        with patch('model.Model.ask', fake):
            for question in ('vendors payment terms', 'severe weather'):
                textsearch.ask(self.db, 'https://www.sec.gov/fake.htm', 'FAKE', question, 'files', '2026-12-27')
        self.assertEqual(len(set(seen)), 2)


class Service(unittest.TestCase):
    def post(self, path, headers=None, body=b'{}'):
        handler = Mock(path=path, rfile=io.BytesIO(body))
        handler.server.server_port = service.PORT
        handler.headers = {'Host': f'127.0.0.1:{service.PORT}', 'Content-Length': str(len(body)), **(headers or {})}
        service.Handler.do_POST(handler)
        code, result = handler.reply.call_args.args
        if code != 200:
            raise HTTPError(path, code, '', {}, None)
        return result

    def test_web_pages_are_refused(self):
        with self.assertRaises(HTTPError) as error:
            self.post('/daily', {'Origin': 'https://example.com'})
        self.assertEqual(error.exception.code, 403)

    def test_daily_route(self):
        summary = dict(data_date='d', total=5, built=5, changed=0, failed=[], changes=[])
        with patch('cards.daily', return_value=summary) as built, patch('service.log'), patch('bot.push') as push, \
                patch('bot.portfolio', return_value=['EXM']), patch('bot.state_file', return_value=(None, {})), \
                patch('cards.to_cik', return_value='0000000001'), \
                patch('notify.settings', return_value=dict(TELEGRAM_TOKEN='fake', TELEGRAM_CHAT_ID='1')):   # no network
            self.assertEqual(self.post('/daily')['built'], 5)
        built.assert_called_once_with(refresh=True, firms=['0000000001'])   # the same list the bot keeps
        push.assert_called_once()

    def test_daily_route_runs_once_a_day(self):
        with patch('bot.state_file', return_value=(None, {'sent': cards.today()})), patch('bot.portfolio', return_value=['EXM']), \
                patch('cards.daily') as built, patch('bot.push') as push:
            self.assertEqual(self.post('/daily')['skipped'], 'already sent today')
        built.assert_not_called()
        push.assert_not_called()


class Telegram(unittest.TestCase):
    def test_without_settings_nothing_is_sent(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(notify, 'ROOT', Path(tmp)), \
                patch('notify.settings', return_value={}), patch('notify.queue_path', return_value=Path(tmp)/'queue'), \
                patch('notify.telegram', side_effect=AssertionError('network')):
            self.assertEqual(notify.send('x')['sent'], 0)
            self.assertIn('not sent', (Path(tmp) / 'out' / 'outbox.txt').read_text())

    def test_message_to_a_local_stand_in(self):
        with tempfile.TemporaryDirectory() as tmp, patch('notify.queue_path', return_value=Path(tmp)/'queue'), \
                patch('notify.settings', return_value=dict(TELEGRAM_TOKEN='fake', TELEGRAM_CHAT_ID='1')), \
                patch('http.client.HTTPConnection') as conn, \
                patch.dict(os.environ, TELEGRAM_BASE_URL='http://127.0.0.1:123'):
            response = io.BytesIO(b'{"ok": true}')
            response.status = 200
            conn.return_value.getresponse.return_value = response
            text = notify.message(dict(data_date='2026-12-27', built=20, total=20, failed=[], changes=[
                dict(ticker='AAA', new_report=True, rule_before='S4', rule_now='S3',
                     report=dict(form='10-Q', filed='2026-12-26', url='https://www.sec.gov/x'))]))
            self.assertEqual(notify.send(text)['sent'], 1)
            request = conn.return_value.request.call_args.args
            self.assertEqual(request[:2], ('POST', '/botfake/sendMessage'))
            self.assertIn('AAA: new 10-Q', json.loads(request[2])['text'])


class Workflow(unittest.TestCase):
    def test_n8n_file_is_consistent(self):
        w = json.loads((app.ROOT / 'n8n' / 'daily_cards.json').read_text())
        names = {n['name'] for n in w['nodes']}
        for source, out in w['connections'].items():
            self.assertIn(source, names)
            self.assertTrue(all(t['node'] in names for branch in out['main'] for t in branch))
        urls = [n['parameters']['url'] for n in w['nodes'] if 'url' in n['parameters']]
        self.assertTrue(urls and all(u.startswith(f'http://127.0.0.1:{service.PORT}/') for u in urls))
        self.assertIn('n8n-nodes-base.scheduleTrigger', {n['type'] for n in w['nodes']})


if __name__ == '__main__':
    unittest.main()
