import io
import tempfile
import unittest
from contextlib import redirect_stdout, ExitStack
from pathlib import Path
from unittest.mock import patch

import invest
import rag_eval
from tests.test_invest import FIXTURE, FILING
import metrics


class Balance(unittest.TestCase):
    def gap(self, **values):
        facts = [dict(tag=k, id=k, value=v, unit='USD', end='2025-12-31', start=None, filed='2026-03-01')
                 for k, v in values.items()]
        return [r for r in metrics.compute(facts) if r['name'] == 'balance_gap']

    def test_components_and_real_error(self):
        row = dict(Assets=100, Liabilities=60, StockholdersEquity=35, MinorityInterest=5)
        gap, = self.gap(**row)
        self.assertEqual(gap['value'], 0)
        self.assertIn('MinorityInterest', gap['ids'])
        self.assertEqual(self.gap(**dict(row, Assets=101))[0]['value'], 1)
        del row['Liabilities']
        self.assertEqual(self.gap(**row), [])

    def test_total_once(self):
        row = dict(Assets=100, Liabilities=60, MinorityInterest=5,
                   StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest=40)
        for extra in ({}, dict(StockholdersEquity=35)):
            gap, = self.gap(**row, **extra)
            self.assertEqual(gap['value'], 0)
            self.assertNotIn('MinorityInterest', gap['ids'])


class Brief(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        recent = dict(form=['8-K','10-Q','10-K','10-K','4'],
                      filingDate=['2023-07-01','2023-06-30','2023-06-18','2023-06-17','2023-06-20'],
                      items=['1.03','','','',''], reportDate=['']*5,
                      accessionNumber=list('12345'), primaryDocument=list('abcde'))
        self.subs = dict(cik='886158', name='Fixture', tickers=['BBBY'], sic='5700', filings=dict(recent=recent))
        for key, value in [('cards.today','2023-07-01'), ('cards.to_cik','886158'),
                           ('cards.load',(FIXTURE,self.subs))]:
            stack.enter_context(patch(key, return_value=value))
        stack.enter_context(patch('textsearch.INDEX', Path(folder)/'index.sqlite'))
        self.get = stack.enter_context(patch('sec.get', return_value=FILING.replace(
            'Our vendors', 'Our credit facility provides funds. Loan covenants limit debt. Our vendors').encode()))

    def output(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            invest.main(list(args))
        return out.getvalue()

    def test_window(self):
        text = self.output('digest','ABC','XYZ','--offline')
        for line in ['ABC as of', 'XYZ as of', '2023-06-18 10-K https://www.sec.gov/',
                     '2023-07-01 8-K', '2023-06-30 10-Q', '8-K alert', 'Equity']:
            self.assertIn(line, text)
        self.assertNotIn('2023-06-17 10-K', text)
        self.assertNotIn('2023-06-20 4', text)
        self.subs['filings']['recent']['form'] = []
        self.assertIn('No filings', self.output('digest','ABC'))

    def test_answers(self):
        text = self.output('analyze','ABC')
        for line in ['ISSUER RISK CARD', 'Below 1.1', '"Our credit facility provides funds."',
                     '"Loan covenants limit debt."', '"Our vendors', 'Latest 10-K 2023-06-18']:
            self.assertIn(line, text)
        self.assertEqual(text.count('/3/c#:~:text='), 3)
        self.assertTrue(text.rstrip().endswith('Not investment advice.'))

    def test_missing(self):
        self.subs['filings']['recent']['form'] = []
        self.assertEqual(self.output('analyze','ABC').count('NOT FOUND IN SOURCES'), 3)

    def test_sets(self):
        for name in ('golden', 'holdout', 'holdout2'):
            self.assertEqual(set(rag_eval.golden(name)['reports']), set(rag_eval.reports(name)))
