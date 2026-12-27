"""Asks for the free Alpha Vantage key without showing it and puts it into .env next to the program."""
import getpass
from pathlib import Path
import re
import sys
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import notify


def save(key):
    path = notify.ROOT / '.env'
    old = path.read_text() if path.exists() else ''
    kept = [line for line in old.splitlines() if not line.startswith('ALPHAVANTAGE_KEY=')]
    notify.atomic_write(path, '\n'.join(kept + [f'ALPHAVANTAGE_KEY={key}']) + '\n')


def main():
    if not sys.stdin.isatty():
        raise SystemExit('Запусти в Terminal.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        key = getpass.getpass('Вставь ключ Alpha Vantage (при вводе не виден) и нажми Enter: ').strip()
    if not re.fullmatch(r'[A-Za-z0-9]{8,40}', key):
        raise SystemExit('Не похоже на ключ, ничего не записано.')
    save(key)
    print('Ключ записан в .env. Цены появятся в следующей сводке.')


if __name__ == '__main__':
    main()
