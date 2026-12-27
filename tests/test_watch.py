import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import hypotheses
import notify

TODAY = date(2026, 12, 27)
SUBS = dict(cik='886158', name='Example Co', tickers=['EXM'], filings=dict(recent=dict(
    form=['8-K', '8-K', 'NT 10-Q', '8-K'], items=['2.04,9.01', '8.01', '', '1.03'],
    filingDate=['2026-12-20', '2026-12-21', '2026-12-22', '2026-10-01'],
    accessionNumber=['0-26-1', '0-26-2', '0-26-3', '0-26-4'], primaryDocument=['a.htm', 'b.htm', 'c.htm', 'd.htm'])))


def rss(*titles):
    body = ''.join(f'<item><title>{t}</title><link>https://example.org/{i}</link>'
                   f'<pubDate>Mon, 21 Dec 2026 12:00:00 GMT</pubDate></item>' for i, t in enumerate(titles))
    return f'<rss><channel>{body}</channel></rss>'.encode()


def feeds(name, offline):
    return rss('Federal Reserve issues FOMC statement', 'Approval of an application') if name == 'ФРС' \
        else rss('Interview with a board member')


class Watch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target in (patch.object(hypotheses, 'ROOT', self.root), patch.object(notify, 'ROOT', self.root),
                       patch.object(hypotheses.cards, 'to_cik', return_value='0000886158')):
            target.start()
            self.addCleanup(target.stop)

    def run_watch(self, subs=None, feed=feeds):
        out = io.StringIO()
        with patch.object(hypotheses.sec, 'jget', **(subs or dict(return_value=SUBS))), \
                patch.object(hypotheses, 'feed_bytes', side_effect=feed), redirect_stdout(out):
            code = hypotheses.run(['EXM'], today=TODAY)
        return code, out.getvalue()

    def test_fields_advice_and_window(self):
        code, out = self.run_watch()
        known, _ = hypotheses.read_journal()
        self.assertEqual(code, 0)
        self.assertEqual(len(known), 3)                # 2.04, NT 10-Q, FOMC; the old 1.03 is outside the window
        for h in known.values():
            self.assertTrue(all(h[k] for k in ('statement', 'link', 'deadline', 'refuted_if')))
            self.assertIn(h['advice'], ('следить', 'проверить'))
        self.assertIn('[ничего] записей без правила: 3', out)
        self.assertIn('Модель: не использовалась', out)

    def test_repeat_adds_and_sends_nothing(self):
        self.run_watch()
        outbox = (self.root / 'out' / 'outbox.txt').read_text()
        self.assertEqual(outbox.count('СРОЧНО: проверить'), 1)
        self.assertNotIn('NT 10-Q', outbox)            # not urgent
        _, out = self.run_watch()
        self.assertIn('Новых гипотез: 0; уже были в журнале: 3', out)
        self.assertEqual((self.root / 'out' / 'outbox.txt').read_text(), outbox)

    def test_no_network_is_said_aloud(self):
        def down(name, offline):
            raise URLError('no network')
        code, out = self.run_watch(dict(side_effect=RuntimeError('Download failed')), down)
        self.assertEqual(code, 1)
        self.assertIn('Ничего не проверено', out)
        self.assertEqual(out.count('ОШИБКА'), 3)
        self.assertFalse((self.root / 'out' / 'outbox.txt').exists())

    def test_one_feed_down_keeps_the_rest(self):
        def half(name, offline):
            if name == 'ЕЦБ':
                raise URLError('refused')
            return feeds(name, offline)
        code, out = self.run_watch(feed=half)
        self.assertEqual(code, 1)
        self.assertIn('European Central Bank', out)
        self.assertEqual(len(hypotheses.read_journal()[0]), 3)

    def test_mention_of_a_future_rule_is_not_a_final_rule(self):
        def key(title):
            return [r[0] for r in hypotheses.match(dict(source='ФРС', title=title))]
        self.assertEqual(key('Requirement stays until its final rule revising it takes effect'), [])
        self.assertEqual(key('Agencies issue final rule on capital'), ['final'])

    def test_long_list_is_split(self):
        h = dict(id='H-1', source='SEC', published='2026-12-20', title='8-K 2.04', statement='x' * 900, link='https://e',
                 deadline='2027-01-01', refuted_if='y', advice='проверить', urgent=True)
        packed = hypotheses.messages([dict(h, id=f'H-{i}') for i in range(9)])
        self.assertGreater(len(packed), 1)
        self.assertTrue(all(len(text) <= 3900 for _, text in packed))
        self.assertEqual(sum(len(ids) for ids, _ in packed), 9)


if __name__ == '__main__':
    unittest.main()
