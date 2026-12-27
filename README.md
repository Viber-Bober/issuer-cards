# issuer-cards

Risk cards for US public companies, built from SEC EDGAR filings: figures, formulas, rules, and the place in the report where an answer comes from.
Python 3.9+ (tested with 3.10), standard library only. No share prices, no trading, no investment advice.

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
Set `FILING_UA="Your Name your-address"` or put the same line into `sec_contact.txt` (ignored by git).

```sh
./run.sh                 # screen, cards, one issuer card, search test
./run.sh --offline       # the same from data/cache, after a first online run
python3 invest.py daily
python3 invest.py card 886158 --date 2022-04-20
python3 invest.py search 886158 "Can vendors change payment terms?" --date 2022-04-20
python3 invest.py ask 886158 "Can vendors change payment terms?" --date 2022-04-20 --llm codex
python3 invest.py screen        # or: eval, check-score, serve
```

The downloaded SEC responses take about 100 MB in `data/`. Results are written to `out/` and `cards/`.
`ask` needs the Codex CLI (`--llm codex`); by default the request is written to `model_io/` and the answer is read from there.

## n8n schedule

`n8n/daily_cards.json` runs every day at 07:13 (Europe/Prague): `POST /daily` to the local service, `POST /notify` when something changed, `POST /error` on failure.

```sh
bash scripts/install_n8n.sh         # macOS: n8n and the service, localhost only, start at login
bash scripts/install_n8n.sh --off
```

For Telegram, create `.env` with `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`. Without it the message goes to `out/outbox.txt`.

## Tests

```sh
python3 invest.py test
```

19 tests, offline.

## Measured on 27 December 2026

- Cards were built for 20 of 20 companies.
- Search, two real 10-K reports (BBBY, WSM), 21 of 24 questions measurable: a right passage in the top five for 16, first for 11. The reference is automatic (patterns), not a human judgement.
- Screen, all companies: 2,476 in 2025, 495 flagged; in 2012-2024 profitability fell the next year for 66% of flagged companies and 47% of the rest.
- Screen, profitable companies only: 1,487 and 297; 71% against 53%. This filter was added after the first run, so it is not an independent check.
- The n8n workflow fired on its own schedule in n8n 2.49.9 on Linux. On macOS the installer set up n8n and the service, and a run built 20 of 20 cards.

Thresholds are not validated on outcomes.

---

By Yaroslav Mykolaienko. Built with AI coding agents.
