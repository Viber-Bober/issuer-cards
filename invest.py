#!/usr/bin/env python3
"""Issuer analysis v1. SEC filings -> figures -> rules -> card; search in annual reports; screen; service.

  python3 invest.py all                      everything, one command (--offline: saved files only)
  python3 invest.py digest DTM RPM
  python3 invest.py analyze DTM
  python3 invest.py watch [DTM RPM]          SEC + Fed and ECB feeds -> hypotheses, journal, urgent notice
  python3 invest.py journal                  every hypothesis recorded so far
  python3 invest.py bot --env FILE           Telegram assistant and the daily summary (--send: summary once)
  python3 invest.py day [--env FILE]         the daily chain once: cards, watch, summary, picture, file
  python3 invest.py add AAPL                 virtual list; also: remove AAPL
  python3 invest.py copilot [--out PATH]     data/copilot/portfolio.md for an assistant that reads files
  python3 invest.py daily                    cards for the 20 firms in watchlist.json
  python3 invest.py card 886158 --date 2022-04-20
  python3 invest.py screen                   earnings far above free cash flow: today and on history
  python3 invest.py search 886158 "Can suppliers tighten payment terms?" --date 2022-04-20
  python3 invest.py ask 886158 "..." --llm codex      a model answers from the found passages only
  python3 invest.py eval                     measures the search on real annual reports
  python3 invest.py check-score              explains the one difference from the reference score
  python3 invest.py serve                    local service for n8n
  python3 invest.py test
"""
import argparse
import contextlib
import io
import os
import shutil
import sys
import unittest

import app
import sec


def quiet(fn, *args, **kw):
    with contextlib.redirect_stdout(io.StringIO()):   # reused code prints file names
        return fn(*args, **kw)


def screen_cmd(offline):
    import screen
    r = quiet(screen.run, offline)
    a, b = r['history'], r['profitable_only']['history']
    print(f"screen {r['current']['year']}: {r['current']['universe']} firms, {r['current']['flagged']} flagged; "
          f"history fell {a['flagged_fell']:.0%} vs {a['rest_fell']:.0%}. Profitable only: "
          f"{r['profitable_only']['current']['universe']} / {r['profitable_only']['current']['flagged']}, "
          f"{b['flagged_fell']:.0%} vs {b['rest_fell']:.0%}. -> out/screen.md")


def daily_cmd(offline):
    import cards
    s = quiet(cards.daily, refresh=not offline)
    print(f"cards: {s['built']} of {s['total']} built, rules {s['rules']}, changed {s['changed']}, "
          f"failed {len(s['failed'])} -> out/index.html")
    for f in s['failed']:
        print('  failed', f['cik'], f['error'])


def card_cmd(who, date):
    import issuer
    c, path = quiet(issuer.build, who, date)
    ok = sum(n['found'] for n in c['numbers_checked'])
    print(f"card {c['ticker']} {c['data_date']}: {c['rule']}; places found {sum(p['found'] for p in c['places'])}; "
          f"figures found in the report text {ok} of {len(c['numbers_checked'])} -> out/{path.name}")
    if c['text_note']:
        print('  ' + c['text_note'])


def eval_cmd(dataset='golden'):
    import rag_eval
    r = quiet(rag_eval.run, dataset)
    print(f"questions {r['questions']}, matching {r['with_a_right_place']}, "
          f"hit@1 {r['hit_at_1']}, hit@5 {r['hit_at_5']}, missing reports {len(r['not_measured'])}")


# on macOS the Codex CLI ships inside the ChatGPT app and is not on PATH
CODEX_IN_APP = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS'


def find_codex():
    """Makes the name `codex`, which vendor/model.py calls, resolvable."""
    if not shutil.which('codex'):
        os.environ['PATH'] = os.environ.get('PATH', '') + os.pathsep + CODEX_IN_APP
        if not shutil.which('codex'):
            raise SystemExit('Codex CLI not found, neither on PATH nor in ' + CODEX_IN_APP)


def passages(who, question, date, mode=None):
    import cards
    import issuer
    import textsearch
    cik = cards.to_cik(who)
    subs = sec.jget(sec.submissions_url(cik))
    cutoff = date or cards.today()
    report = issuer.annual_report(subs, cutoff)
    if not report:
        raise SystemExit('No 10-K filed up to ' + cutoff)
    name = next((k for k, v in sec.CONFIG.items() if isinstance(v, str) and v == cik), None) or (subs.get('tickers') or [cik])[0]
    db = textsearch.connect()
    textsearch.add(db, name, report['form'], report['filed'], report['url'])
    if not mode:
        print(textsearch.show(textsearch.search(db, report['url'], question)))
        return
    if mode == 'codex':
        find_codex()
    hits, kept, rejected = textsearch.ask(db, report['url'], name, question, mode, cutoff)
    for s in kept:
        h = next(h for h in hits if h['id'] == s['ids'][0])
        print(f"- {s['text']}\n  \"{s['quote']}\"\n  {h['place']}\n  {textsearch.link(report['url'], s['quote'])}")
    print(f'{len(kept)} sentence(s) accepted, {len(rejected)} rejected by the checker.')
    if not kept:
        print('NOT FOUND IN SOURCES')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Issuer analysis v1 (SEC EDGAR). Not investment advice.')
    ap.add_argument('command', choices=['digest', 'analyze', 'watch', 'journal', 'bot', 'day', 'add', 'remove', 'copilot', 'all', 'daily', 'card', 'screen', 'search', 'ask', 'eval', 'check-score', 'serve', 'test'])
    ap.add_argument('who', nargs='?', help='ticker or CIK')
    ap.add_argument('question', nargs='?')
    ap.add_argument('extra', nargs='*')
    ap.add_argument('--date', help='use filings up to this day, YYYY-MM-DD')
    ap.add_argument('--llm', choices=['codex', 'files'], default='files')
    ap.add_argument('--env', help='bot, watch: file with TELEGRAM_TOKEN and TELEGRAM_CHAT_ID')
    ap.add_argument('--send', nargs='?', const='', metavar='TICKER', help='bot: send the summary once (and this card), then stop')
    ap.add_argument('--at', default='08:00', help='bot: time of the daily summary, HH:MM; "" switches it off')
    ap.add_argument('--out', help='bot, copilot: one more copy of portfolio.md, a file or a folder')
    ap.add_argument('--offline', action='store_true', help='only files already saved in data/cache')
    ap.add_argument('--set', dest='dataset', choices=['golden', 'holdout', 'holdout2'], default='golden')
    a = ap.parse_intermixed_args(argv)
    if a.extra and a.command not in ('digest', 'watch'):
        ap.error('unexpected arguments')
    old = sec.CACHE_ONLY
    sec.CACHE_ONLY = a.offline
    try:
        return dispatch(a, ap)
    finally:
        sec.CACHE_ONLY = old


def dispatch(a, ap):
    if a.command in ('digest', 'analyze'):
        import brief
        firms = [x for x in [a.who, a.question, *a.extra] if x]
        if not firms or (a.command == 'analyze' and len(firms) != 1):
            ap.error('give one ticker for analyze or one or more for digest')
        if a.date:
            ap.error('these commands use the current date')
        return brief.run(firms, a.command == 'analyze', a.offline)
    if a.command in ('add', 'remove', 'copilot'):
        import bot
        if a.env:
            bot.contact_from(a.env)
        try:
            if a.command == 'copilot':
                print('Записано: ' + ', '.join(map(str, bot.copilot(a.out))))
            elif not a.who:
                ap.error('give a ticker')
            else:
                print(bot.change_portfolio(a.who.upper(), a.command == 'add'))
        except (RuntimeError, OSError) as error:
            sys.exit(f'Не получилось: {error}')
        return
    if a.command == 'day':
        import bot
        if a.out:
            os.environ['COPILOT_OUT'] = a.out
        if a.env:                                         # with settings: the same result goes to Telegram
            sys.exit(bot.push(bot.prepare(a.env)))
        text, picture = bot.daily_summary()
        print(text)
        print(f'Картинка: {picture}' if picture else 'Картинка не построена: не найден Google Chrome.')
        return
    if a.command == 'bot':
        import bot
        if a.out:
            os.environ['COPILOT_OUT'] = a.out
        env = bot.prepare(a.env)
        try:
            sys.exit(bot.push(env, a.send) if a.send is not None else bot.serve(env, at=a.at))
        except KeyboardInterrupt:
            print('\nБот остановлен.')
            return
    if a.command in ('watch', 'journal'):
        import hypotheses
        if a.env and a.command == 'watch':
            import bot
            bot.prepare(a.env)
        if a.date:
            ap.error('these commands use the current date')
        if a.command == 'journal':
            sys.exit(hypotheses.show())
        import bot                                        # without tickers: the same list the bot keeps
        sys.exit(hypotheses.run([x for x in [a.who, a.question, *a.extra] if x] or bot.portfolio(), a.offline))
    if a.command == 'all':
        failed = 0
        for label, step in (('screen', lambda: screen_cmd(a.offline)), ('cards', lambda: daily_cmd(a.offline)),
                            ('issuer card', lambda: card_cmd('886158', '2022-04-20')), ('search test', eval_cmd)):
            try:
                step()
            except Exception as error:  # show which step failed and go on
                failed += 1
                print(f'{label} FAILED: {type(error).__name__}: {error}')
        print(f"requests to SEC: {sec.stats['network']}; steps failed: {failed}")
        sys.exit(1 if failed else 0)
    if a.command == 'daily':
        daily_cmd(a.offline)
    elif a.command == 'screen':
        screen_cmd(a.offline)
    elif a.command == 'eval':
        eval_cmd(a.dataset)
    elif a.command in ('card', 'search', 'ask'):
        if not a.who:
            ap.error('give a ticker or CIK')
        if a.command == 'card':
            card_cmd(a.who, a.date)
        elif not a.question:
            ap.error('give a question')
        else:
            passages(a.who, a.question, a.date, a.llm if a.command == 'ask' else None)
    elif a.command == 'check-score':
        import piotroski_check
        value, start, end = quiet(piotroski_check.main)
        print(f'Piotroski F {value}, beginning assets {start}, year-end assets {end} -> out/piotroski_check.md')
    elif a.command == 'serve':
        import service
        service.serve()
    elif a.command == 'test':
        suite = unittest.defaultTestLoader.discover(str(app.ROOT / 'tests'))
        sys.exit(0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1)


if __name__ == '__main__':
    main()
