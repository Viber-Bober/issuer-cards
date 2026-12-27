"""Interactive setup for one private Telegram chat."""
import getpass
import os
from pathlib import Path
import re
import subprocess
import sys
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import notify


def choose(token):
    for attempt in range(4):
        try:
            updates = notify.telegram(token, 'getUpdates')
        except notify.Conflict:
            print('HTTP 409. A webhook or another reader is active.')
            break
        chats = {}
        for update in updates:
            chat = update.get('message', {}).get('chat', {})
            if chat.get('type') == 'private' and chat.get('id', 0) > 0:
                chats[chat['id']] = chat.get('first_name', '?')
        if len(chats) == 1:
            cid, name = next(iter(chats.items()))
            if input(f'Use {name} ({cid})? y/n ').lower() == 'y':
                return cid
            break
        if chats:
            for n, (cid, name) in enumerate(chats.items(), 1):
                print(f'{n}. {name} ({cid})')
            choice = input('Chat number or Enter for manual entry: ')
            if choice.isdecimal() and 1 <= int(choice) <= len(chats):
                return list(chats)[int(choice) - 1]
            break
        if attempt < 3:
            input('Send /start to the bot and press Enter. ')
    raw = input('Private numeric chat ID (Enter cancels): ').strip()
    if raw.isdecimal() and int(raw) > 0:
        chat = notify.telegram(token, 'getChat', chat_id=int(raw))
        if chat.get('type') == 'private' and chat.get('id') == int(raw):
            return int(raw)
    raise SystemExit('No verified private chat selected.')


def save(token, cid):
    path = notify.ROOT / '.env'
    old = path.read_bytes().decode() if path.exists() else ''
    kept = ''.join(line for line in old.splitlines(True)
                   if not re.match(r'^\s*(?:export\s+)?TELEGRAM_(TOKEN|CHAT_ID)\s*=', line))
    if kept and not kept.endswith('\n'):
        kept += '\n'
    notify.atomic_write(path, kept + f'TELEGRAM_TOKEN={token}\nTELEGRAM_CHAT_ID={cid}\n')


def restart():
    if sys.platform == 'darwin':
        target = f'gui/{os.getuid()}/local.invest.service'
        try:
            for args in (['print'], ['kickstart', '-k']):
                subprocess.run(['launchctl', *args, target], check=True, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            print('Restarted local.invest.service.')
            return
        except (OSError, subprocess.CalledProcessError):
            pass
    print('bash scripts/install_n8n.sh')


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Run in an interactive terminal.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        token = getpass.getpass('Bot token: ').strip()
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token):
        raise SystemExit('Invalid token format.')
    try:
        bot = notify.telegram(token, 'getMe')
    except RuntimeError:
        raise SystemExit('Telegram did not accept the token, or there is no network. Run the command again.') from None
    print('@' + bot['username'])
    cid = choose(token)
    save(token, cid)
    notify.deliver({'TELEGRAM_TOKEN': token, 'TELEGRAM_CHAT_ID': str(cid)}, 'SEC cards test.')
    print('Test sent.')
    notify.flush()
    restart()


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt):
        raise SystemExit('Setup interrupted or failed. Check Telegram and local file permissions.') from None
