import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app
import cards
import notify
import textsearch
from scripts import telegram_setup as setup


class Ranking(unittest.TestCase):
    def rank(self, question, *rows):
        chunks = [dict(id=i, text=body, title=title, section='1', p_from=1, p_to=1,
                       company='Example', form='10-K', filed='today') for i, (body, title) in enumerate(rows)]
        with patch.object(textsearch, 'load', return_value=chunks):
            return [h['id'] for h in textsearch.search(None, 'url', question)]

    def test_filler(self):
        self.assertEqual(self.rank('Please tell me about rent', ('Please tell me', ''), ('rent', '')), [1])

    def test_synonyms(self):
        self.assertEqual(self.rank('debt', ('borrowings', ''), ('debt', ''), ('indebtedness', '')), [1, 0, 2])

    def test_filing_phrase(self):
        self.assertEqual(self.rank('patents', ('Property taxes', ''), ('Intellectual property', ''),
                                   ('Patents', '')), [2, 1])

    def test_expansion_stays_in_one_group(self):
        self.assertEqual(self.rank('merger', ('Purchase price', ''), ('Acquisition', '')), [1])

    def test_proximity(self):
        self.assertEqual(self.rank('lease costs', ('lease renewal costs', ''), ('new lease costs', '')), [1, 0])

    def test_title(self):
        self.assertEqual(self.rank('rent', ('lease', 'rent'), ('rent', 'lease')), [1, 0])


class Guard(unittest.TestCase):
    def test_source(self):
        for pattern in ('*.py', '*.sh', 'scripts/*.py', 'scripts/*.sh', 'tests/*.py', 'n8n/*.json'):
            for path in app.ROOT.glob(pattern):
                source = path.read_text()
                if re.search('alpa' + 'ca|APCA' + '_API', source, re.I):
                    self.fail(f'Unexpected data provider in {path.name}')
                if re.search(r'[0-9]{6,12}:[A-Za-z0-9_-]{30,}', source):
                    self.fail(f'Possible token in {path.name}')

    def test_public_fields(self):
        private = dict(price='secret', holdings='secret', shares='secret', position='secret')
        change = dict(ticker='ABC', rule_before='S1', rule_now='S2', new_report=True,
                      report=dict(form='10-K', filed='today', **private), **private)
        text = notify.message(dict(data_date='today', built=1, total=1, changes=[change], **private))
        self.assertNotRegex(text.lower(), 'price|holding|secret|position|shares')


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        root = patch.object(notify, 'ROOT', self.root)
        root.start()
        self.addCleanup(root.stop)

    def test_backup(self):
        with patch.object(cards, 'HISTORY', self.root / 'cards.sqlite'):
            self.assertEqual(cards.backup(), 'failed')
            db = sqlite3.connect(cards.HISTORY)
            db.execute('create table sample(a)')
            db.close()
            self.assertEqual(cards.backup(), 'ok')
            self.assertEqual(cards.backup(), 'ok')
            path, = (self.root / 'backup').glob('*.sqlite')
            copy = sqlite3.connect(path)
            self.assertEqual(copy.execute('select * from sample').fetchall(), [])
            copy.close()

    def test_queue(self):
        path = self.root / 'pending.json'
        for target, value in [('notify.queue_path', path), ('notify.settings', {})]:
            mock = patch(target, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        for i in range(21):
            notify.send(str(i))
        notify.settings.return_value.update(TELEGRAM_TOKEN='fake', TELEGRAM_CHAT_ID='7')
        with patch.object(notify, 'telegram', side_effect=RuntimeError('hidden')):
            for _ in range(3):
                with self.assertRaisesRegex(RuntimeError, '^Telegram delivery failed$'):
                    notify.send('20')
            notify.flush()
        self.assertEqual(json.loads(path.read_text()), list(map(str, range(1, 21))))
        with patch.object(notify, 'telegram') as api:
            notify.send('20')
            self.assertEqual(api.call_count, 20)
        self.assertEqual(json.loads(path.read_text()), [])

    def test_host(self):
        with patch.dict(os.environ, TELEGRAM_BASE_URL='http://127.0.0.1:123@other.invalid'), \
                patch('http.client.HTTPSConnection') as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(RuntimeError):
                notify.telegram('fake', 'getMe')
            conn.assert_called_once_with('api.telegram.org', timeout=15)

    def test_save(self):
        path = self.root / 'settings.txt'
        with patch.object(notify, 'ROOT') as root:
            root.__truediv__.return_value = path
            self.check_save(path)

    def check_save(self, path):
        path.write_text('KEEP=yes\nTELEGRAM_TOKEN=old\n# comment')
        setup.save('fake', 12)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.read_text(), 'KEEP=yes\n# comment\nTELEGRAM_TOKEN=fake\nTELEGRAM_CHAT_ID=12\n')

    def test_private(self):
        updates = [dict(message=dict(chat=dict(type=t, id=i))) for i, t in enumerate(['group', 'private'], 1)]
        with patch.object(notify, 'telegram', return_value=updates) as api, patch('builtins.input', return_value='y'):
            self.assertEqual(setup.choose('fake'), 2)
            api.assert_called_once_with('fake', 'getUpdates')

    def test_conflict(self):
        with patch.object(notify, 'telegram', side_effect=[notify.Conflict(), dict(type='channel', id=3)]), \
                patch('builtins.input', return_value='3'), patch('builtins.print'):
            with self.assertRaises(SystemExit):
                setup.choose('fake')
