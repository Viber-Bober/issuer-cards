# issuer-cards

Risk cards for US public companies, built from SEC EDGAR filings: figures, formulas, rules, and the place in the report where an answer comes from.
Python 3.9+ (tested with 3.10), standard library with SQLite FTS5, macOS or Linux (file locking uses fcntl). No share prices, no trading, no investment advice.

## What it does

- Loads filed figures from the SEC API and computes Altman Z'', Ohlson O, Zmijewski X, Beneish M, Piotroski F, DuPont and accruals. A missing figure is reported, not guessed.
- Applies illustrative rules in code: S2 stop (8-K item 1.03, 2.04 or 4.02 in the past year), S3 flag (Z'' below 1.1, Ohlson or Zmijewski p of 0.5 or more, or negative equity), S4 no flags, NOT DECIDED when none of the three failure formulas can be computed.
- Searches annual report text (BM25 in SQLite) and names the place. A model answer is optional; a sentence is accepted only with a verbatim quote from a retrieved passage.
- Tests on history whether earnings far above free cash flow are followed by lower profitability.
- Rebuilds cards for the companies in `watchlist.json` on an n8n schedule and reports changes to Telegram.

## Flow

```mermaid
flowchart LR
  S[SEC EDGAR] --> L[sec.py<br>loader and cache]
  L --> C[cards.py<br>figures and rules]
  L --> T[textsearch.py<br>report passages]
  C --> O[cards and dossiers]
  T --> A[answer with quote]
  N[n8n schedule] --> V[service.py<br>127.0.0.1:8766]
  V --> C
  V --> M[Telegram or out/outbox.txt]
```

## Run

The SEC asks automated clients to name a contact; report texts on `www.sec.gov` are not downloaded without one.
Run `export FILING_UA="Your Name your-address"` or put the same line into `sec_contact.txt` (ignored by git).

```sh
./run.sh                 # screen, cards, one issuer card, search test
./run.sh --offline       # the same from data/cache, after a first online run
python3 invest.py digest DTM RPM
python3 invest.py analyze DTM
python3 invest.py daily
python3 invest.py eval --set holdout   # also golden or holdout2
python3 invest.py card 886158 --date 2022-04-20
python3 invest.py search 886158 "Can vendors change payment terms?" --date 2022-04-20
python3 invest.py ask 886158 "Can vendors change payment terms?" --date 2022-04-20 --llm codex
python3 invest.py screen        # or: eval, check-score, serve
```

### Reading the results

- `digest TICKER [TICKER ...]` prints exact 8-K, 10-Q and 10-K forms from SEC recent submissions. The window includes today and the previous 13 calendar days by filing date. Each entry has a date and SEC link. The figures and rule alerts use the longer card history, even on quiet days. A failed ticker leaves later tickers runnable and sets a nonzero exit status.
- `analyze TICKER` prints the card and explains alerts. It answers three questions about credit access, loan conditions and suppliers with excerpts of up to 300 characters from the latest 10-K in recent submissions. Follow the links to check context. A missing match gives `NOT FOUND IN SOURCES`. Neither command calls a language model or sends messages.
- Both refresh SEC filings by default. Add `--offline` to use saved SEC responses, which may be stale. This switch controls SEC downloads only. The balance check uses total equity, or parent equity plus reported minority interest. It skips checks based on inferred liabilities.

The downloaded SEC responses take about 100 MB in `data/`. Results are written to `out/` and `cards/`.
`ask` needs the Codex CLI (`--llm codex`); by default the request is written to `model_io/` and the answer is read from there.

## n8n schedule

`n8n/daily_cards.json` runs every day at 07:13 (Europe/Prague): `POST /daily` to the local service, `POST /notify` when something changed, `POST /error` on failure.

```sh
bash scripts/install_n8n.sh         # macOS: n8n and the service, localhost only, start at login
bash scripts/install_n8n.sh --off
```

Run `python3 scripts/telegram_setup.py` in a terminal to verify a private chat, save settings in `.env` and send a test. Without settings, messages go to `out/outbox.txt`. Up to 20 distinct pending messages can be sent during setup, delivery or a refreshed daily run. Review the queue before connecting. Daily history backups rotate across 14 slots in `data/backup/`.

## Tests

```sh
python3 invest.py test
```

Offline fixtures cover filing windows, quoted answers, consolidated equity, ranking, backups and delivery. HTTP calls are simulated. Live service setup and search accuracy require separate verification.

Thresholds are not validated on outcomes.

---

By Yaroslav Mykolaienko. Built with AI coding agents.
