# issuer-cards

You type the short stock symbol of a US company (for example `DTM`). The program reads what that company itself filed with the US securities regulator, applies fixed rules in code and tells you what to do with it.

One system with one entry, your Telegram chat. It keeps a short list of companies (a **virtual portfolio**, not real holdings), sends you one summary a day in plain Russian with a picture, answers about a company, and writes the same facts to a file an assistant such as Microsoft Copilot can read.

- For each company it says one of three words: **check** (look now), **watch** (keep an eye on it), **nothing** (nothing to do; in the chat it is shown as **calm**).
- In Terminal, `digest` and `analyze` print a rule code instead: **S2**, **S3**, **NOT DECIDED** or **S4** (see the rules table).
- The chat, the summary, `watch` and `journal` speak Russian; `digest` and `analyze` print English. This page gives the Russian words by their meaning.

It is for one person who follows a few stocks and does not want to read long reports to learn which company needs a look. The result goes to your screen and your own Telegram chat, nobody else receives it, and you decide what happens next. It does not give buy or sell advice and does not trade.

## The chain

<p><img src="docs/chain.svg" width="360" alt="Your Telegram changes one list of companies (data/portfolio.json). Then: 1 cards from SEC filings, 2 watch, 3 short summary and picture, sent to Telegram, 4 data/copilot/portfolio.md, which an assistant reads."></p>

The same chain runs for `python3 invest.py day`, for the bot's daily message and for the word `digest` in the chat.

## When to use it

| Moment | Do this |
|---|---|
| every morning | keep the bot window open: after 08:00 it sends the summary by itself, once a day |
| any time | send `digest`, a ticker, or a question |
| the summary says **check** | send that ticker to the bot and open the filing it links |
| the deadline of a hypothesis has passed | send or run `journal`, open the link and judge whether the guess held |

Without the running bot nothing is sent. Events are looked for 14 days back, so if you skip more than two weeks, they are lost.

## Which ticker to type

A ticker is printed next to the company name on any stock exchange or finance site, and on the company's own investor pages. It must be a company that files with the SEC; you can search for it at <https://www.sec.gov/cgi-bin/browse-edgar>. A share class is written with a hyphen, for example `BRK-B`.

| Where you type it | Letter case |
|---|---|
| Terminal commands | any (`dtm` = `DTM`) |
| chat, a message of one word | any |
| chat, inside a question | **capital letters** (`DTM`, then the question). Without one, the question goes to the last company you asked about |

## Words used here

| Word | Meaning |
|---|---|
| SEC | Securities and Exchange Commission, the US regulator of public companies |
| EDGAR | the SEC's free archive of company filings |
| filing | a document a company sent to the SEC |
| 10-K / 10-Q | annual report / quarterly report |
| 8-K | report of one important event; the event type is an "item" number such as 2.04 |
| NT 10-K / NT 10-Q | notice that the annual / quarterly report will be late |
| ticker | short stock symbol, e.g. `DTM` |
| CIK | Central Index Key, the permanent SEC number of a company, e.g. `886158` |
| Fed, ECB | the US central bank (Federal Reserve) and the European Central Bank |
| RSS | a public list of new publications that a program can read |
| FOMC | Federal Open Market Committee, the Fed body that sets the interest rate |
| hypothesis | a guess written down with a link, a deadline and the condition that would prove it wrong |
| journal | the file `data/journal.jsonl`: every hypothesis the program has written down. The word `journal` prints it, in Terminal and in the chat |
| summary | the daily message: main thing, what is new, your companies, money in general, what to do. In the chat the word `digest` asks for it |
| virtual portfolio | the list the program watches; adding a company there buys nothing |
| Alpha Vantage | a data service; its free key gives share prices for your own non-commercial use, 25 requests a day |
| SIC | the industry code SEC gives every company; used to say in words what a new company does |
| card | everything the program knows about one company: figures, formulas, result, links |
| S2, S3, S4, NOT DECIDED | codes of the company result, see the rules table. S2 is the most serious, S4 means no warning sign was found, NOT DECIDED means the program could not judge |
| Altman Z'', Ohlson O, Zmijewski X | three published formulas that estimate financial trouble from report figures |
| Beneish M | score for signs that the reported figures deserve a second look; named after its author |
| Piotroski F | how many of nine signs of a healthy business are met; named after its author |
| DuPont | splits the return on owners' money into profit per sale, sales per asset and use of debt; the method comes from the DuPont company |
| accruals | the part of profit that has not arrived as cash |
| CUSUM | "cumulative sum": adds up small drops of the profit share in sales to catch a slow decline |

The five rows above are extra indicators shown on the full card; they do **not** change the result.

| Word | Meaning |
|---|---|
| equity | what belongs to the owners in the books: assets minus debts |
| p | score from 0 to 1 given by Ohlson or Zmijewski; not a proven probability |
| Codex CLI | a command-line language model of OpenAI, optional |
| Terminal | the macOS window where you type commands |
| Telegram bot | an automatic account in the Telegram messenger |
| n8n | a free tool that runs a chain of steps on a schedule |
| RAG | "retrieval-augmented generation": first find the right paragraphs, then let the model answer from them only |
| `.env` | a small text file with secret settings (here the Telegram key and chat number); never published |
| BotFather | Telegram's own account that creates new bots and gives their secret key |
| `127.0.0.1:8766` (localhost) | an address that works only inside your own computer; 8766 is the port number |
| `vendor/` | folder with modules for formulas, rules and quote checks, written earlier and reused here |
| `git clone` | downloads a copy of this project |
| Python | the programming language this is written in; `python3` runs it |

## What you type and what you get

### In Telegram (the bot must be running)

| You send | What you get |
|---|---|
| `digest` | a text of at most about twelve lines and a picture under it |
| a ticker, e.g. `FICO` | a few lines: name, business and word; the reason with a named link to its filing; the share price if you set a key; the year in words; what else is new |
| the word a card names in its last line | all figures, formulas and links of the last answer |
| `portfolio` | the companies on your list |
| `help` | the words the bot knows |
| `+AAPL`, `-AAPL` (or `add AAPL`, `remove AAPL`) | a question "add or remove?"; the list changes only if your next message is the Russian "yes" that the question asks for. A repeat adds nothing; at most 12 companies |
| `journal` | the nearest five hypotheses of the journal |
| free words in Russian, for example a request to add Apple, a question about the debt of DTM, or a new hypothesis | the Codex model picks **one** action from a fixed list (add, remove, list, card, hypothesis, summary, question); code checks it and does it. Without the model the bot says so and the commands above still work |

### In Terminal (inside the project folder)

| You type | What the program does | What you get |
|---|---|---|
| `python3 invest.py bot --env FILE [--at 08:00]` | waits for your messages and sends the summary once a day after that time, Prague time (`--at ""` switches it off) | the chat above |
| `python3 invest.py day [--env FILE]` | runs the whole chain once | with `--env` the summary and picture arrive in Telegram, without it the text is printed |
| `python3 invest.py add AAPL` / `remove AAPL` | changes the list (no question asked in Terminal) | one line |
| `python3 invest.py copilot [--out PATH]` | writes only the file for the assistant; `--out` makes one more copy, for example into a synced folder | `data/copilot/portfolio.md` |
| `python3 invest.py watch [DTM RPM] [--env FILE]` | only the event check; without tickers uses the 20 example companies of `watchlist.json` | hypotheses, the journal, urgent messages |
| `python3 invest.py journal` | reads the journal | every hypothesis, its deadline and state |
| `python3 invest.py digest DTM RPM` | filings of the last 14 days | dated links, S2/S3/S4, five figures |
| `python3 invest.py analyze DTM` | full card of one company | all indicators, three quotes from the annual report |
| `python3 invest.py test` | tests, no internet needed | `OK` or a list of failures |

`bot --env FILE --send` sends the summary once and stops; `--send DTM` adds the card of DTM.

## The daily summary

1. **Main point**: calm, or whom to look at, and which share moved sharply.
2. **New**: only what you have not been told yet (a filing or a rate move) and what it means. Nothing new is said as such. Central bank headlines are left out: a headline alone says nothing about your companies.
3. **Companies**: only those that are not calm, with the reason; one line names the calm ones; "noticeable" for 5-10% a month. All companies are on the picture.
4. **Background**: two sentences on the cost of borrowing and the euro.
5. **What to do**: nothing, or one action and what to send.

The picture shows the same companies with colours (green calm, yellow watch, red check) and two charts with a line "what this means". It is drawn by Google Chrome on your computer without opening a window; without Chrome you get the text only.

## Price moves

With a price key, a share that moved **4% or more in a day, 7% in a week or 10% in a month** (up or down) is never "calm": the word is at least **watch** and the first line of the summary names it. A month move of 5-10% is listed as "noticeable". The thresholds are in `price_moves.json`. Next to each move stands the whole market over the same days (the SPY fund, one more request a day). Share splits are taken out (one more request per company a week). The program looks for what the company itself filed during the move and shows it, without calling it the reason; if there is nothing, it says so.

Debt larger than assets (negative equity) at three or more year-ends in a row is an old state: the word is **watch**, with a note of the year since which it has been so, not **check** every day.

## The file for an assistant

`data/copilot/portfolio.md` (under 8000 characters): date and time, what is new, and for each company its name, business, word, one reason, figures with dates, monthly price change and SEC links. It contains no keys, chat number or broker data. It is rewritten by every summary, by `copilot`, and by the n8n run. The program does not upload it anywhere: you give it to the assistant yourself or point `--out` to a folder that syncs.

## Where the data comes from and how often

| Data | Source | When it is read |
|---|---|---|
| list of filings, figures of reports | `data.sec.gov`, `www.sec.gov` (official SEC addresses) | every time you run a command or send a message. Only the `daily` command (the one n8n starts at 07:13) reuses saved figures until a new report appears or the copy is 7 days old |
| Fed news | `federalreserve.gov/feeds/press_all.xml`; the Board's site says its information is public domain, cite the Board | on `watch` and for the summary |
| ECB news | `ecb.europa.eu/rss/press.html`; free use with the ECB named as source | on `watch` and for the summary |
| US 10-year rate | US Treasury daily rates, public | for the summary |
| euro in dollars | ECB reference rates, free use with the ECB named as source | for the summary |
| share prices (optional) | Alpha Vantage with **your** free key, one request per company per day, kept in `data/prices/`. For your own use only: prices go only to your screen, your Telegram and the assistant file, never into this repository | for the summary and a ticker |

The bot answers and sends the daily summary only while its Terminal window is open and the computer is awake.

## Steps between your input and the answer

1. The ticker is turned into a CIK using the SEC list.
2. The list of filings and the figures are downloaded and saved in `data/cache/`.
3. Code computes the formulas. A missing figure is reported as "not computed", never guessed.
4. Code applies the rules below and picks the result.
5. The answer is printed or sent. For a question, up to six paragraphs of the latest 10-K are found first and given to the model.

## Rules: company result

Checked from top to bottom. The **first** condition that is true wins.

| Order | Condition (from the data) | Result printed by `digest` / `analyze` | Word in the chat | What to do |
|---|---|---|---|---|
| 1 | an 8-K filed in the last 365 days has item 1.03 (bankruptcy or receivership), 2.04 (a debt may have to be repaid early) or 4.02 (earlier financial statements cannot be relied on) | `S2: stop` | check | open that 8-K today |
| 2 | (chat only: if the sole reason is negative equity that has lasted three year-ends or more, the word is watch) Altman Z'' below 1.1, **or** Ohlson p 0.5 or more, **or** Zmijewski p 0.5 or more, **or** equity below zero | `S3: risk flag present` | check | open the latest report, see which figure caused the flag. One formula can raise a flag while another does not |
| 3 | none of the three formulas could be computed | `NOT DECIDED` | check | read the report yourself |
| 4 | none of the above | `S4: no flags found` | nothing, or watch / check if rule 5 applies | nothing; this is not proof that the company is safe |
| 5 | chat only, after rule 4: a filing of the last 14 days matches the event table below | - | the word of that event; if there are several, check wins over watch | open the filing |

The numbering starts at S2; there is no S1 in this project. Rule 3 gives check because "could not judge" must not look like "nothing to do". Banks and other financial firms: the formulas do not apply to them, the chat card says so. The limits (Altman 1.1 in `signals.json`, Ohlson and Zmijewski 0.5) were not tested against what later happened to companies.

## Rules: events and hypotheses (`watch`)

Every item of the last 14 days gets exactly the words of its matching rows. An item with no row gets **nothing** and no hypothesis. "Urgent" means a separate message at once; it describes the kind of event, not how fresh it is. In the daily chain such a message is sent only for filings of your companies; central bank decisions stay in the journal. The command `watch` sends both.

| What appeared | Word | Urgent | The hypothesis is wrong if | Deadline after publication |
|---|---|---|---|---|
| 8-K item 1.03 | check | yes | a correction withdraws it, or the next 10-Q/10-K does not mention bankruptcy | 135 days |
| 8-K item 2.04 | check | yes | a waiver is announced, or the next report does not show the debt as due early | 135 days |
| 8-K item 4.02 | check | yes | no corrected figures appear | 180 days |
| Fed headline with "FOMC statement" | check | yes | another FOMC statement is published | 35 days |
| ECB headline starting "Monetary policy decisions" | check | yes | another such decision is published | 35 days |
| 8-K item 3.01 (stock exchange rule broken) | check | no | the company says it is fixed | 180 days |
| 8-K item 4.01 (auditor changed) | check | no | the filing and the auditor's letter show no disagreement | 30 days |
| 8-K item 2.06 (assets written down) | check | no | the next report has no such write-down | 135 days |
| NT 10-K / NT 10-Q | check | no | the report arrives within 15 / 5 extra days | 15 / 5 days |
| 8-K item 2.05 (cost of cutting staff or sites) | watch | no | the next report shows no such cost | 135 days |
| 8-K item 5.02 (management change) | watch | no | no further 5.02 filing appears | 90 days |
| 8-K item 1.01 (important contract) | watch | no | the next report says nothing about it | 135 days |
| Fed headline with "propose" or "request comment" | watch | no | no final rule appears | 180 days |
| Fed headline "issues / announces final rule" or "finalizes" | watch | no | the rule is withdrawn, delayed or changed | 180 days |
| ECB headline with "macroprudential" or "financial stability" | watch | no | no further publication on it appears | 180 days |

The program does not check by itself whether a hypothesis came true; you do, after the deadline. Headlines are matched by words, so a headline can be missed.

## Parts and how they pass data

| File | Job | Passes data by |
|---|---|---|
| `invest.py` | takes your command | Python call |
| `bot.py` | chat, the list, the daily chain | messages through `notify.py`, file `data/portfolio.json` |
| `company.py` | name, word, reason and plain description of filings | Python call |
| `summary.py` | summary text, picture, assistant file | `out/summary.png`, `data/copilot/portfolio.md`, `data/summary_state.json` |
| `price_moves.json` | thresholds of price moves | read by `market.py` |
| `hypotheses.py` | event rules, journal | file `data/journal.jsonl`, report `out/watch.txt` |
| `market.py` | Treasury rate, euro rate, share prices | files `data/prices/` |
| `cards.py`, `vendor/` | figures, formulas, rules | files `cards/`, `data/cards.sqlite` |
| `brief.py` | `digest` and `analyze` | screen |
| `sec.py` | only allowed SEC addresses, at most about 3 requests a second | files `data/cache/` |
| `textsearch.py` | finds paragraphs in the 10-K | file `data/search.sqlite` |
| `notify.py` | sends to Telegram or keeps in a queue | files `data/pending_notices.json`, `out/outbox.txt` |
| `service.py`, `n8n/daily_cards.json` | optional daily rebuild of the example cards and of the assistant file | local address `127.0.0.1:8766` |
| `issuer.py`, `screen.py`, `rag_eval.py`, `piotroski_check.py` | research commands, not part of the chain | files `out/` |
| `scripts/telegram_setup.py`, `scripts/price_key.py`, `scripts/install_n8n.sh` | one-time setup | `.env`, system service |
| `rules/`, `tests/`, `prompts/` | fixed test questions, automatic tests, instructions for the model | - |

## Setup from zero

Needs macOS or Linux and Python 3.9 or newer (check with `python3 --version`). No packages to install. Only the optional daily schedule script is macOS only.

```sh
git clone https://github.com/Viber-Bober/issuer-cards.git
cd issuer-cards
python3 invest.py test
```

The SEC asks automated programs to say who is calling. Make a text file `sec_contact.txt` in the folder with one line, your name and e-mail (it is never committed). Without it tickers cannot be looked up.

For Telegram: create a bot in Telegram with `@BotFather`, then run `python3 scripts/telegram_setup.py` and follow it. It writes the file `.env` (secret, never committed). Then:

```sh
python3 invest.py bot --env .env
```

Optional share prices: get a free key at <https://www.alphavantage.co/support/#api-key> and run `python3 scripts/price_key.py`; paste the key (it is not shown) and press Enter. It is added to `.env`.

The window then says, in Russian, that the bot is running. Write `DTM` to your bot. Stop by pressing the Control and C keys together. It answers only the one private chat stored in the settings file.

### Questions to the chat

Write the ticker and then the question in Russian, for example `DTM` followed by a question about its debt. The model (Codex CLI, installed and signed in on the same computer) receives the question, the program's figures and up to six paragraphs of the 10-K. Each of its sentences is shown only with a quote that really stands in that material; numbers and years must be in the quote; buy or sell wording is dropped. The check does not prove the translation is right, so open the link. Without Codex the chat says that the model is not available and sends the card. The word check / watch / nothing is always set by code, never by the model.

### Daily schedule (optional, macOS)

```sh
bash scripts/install_n8n.sh         # installs n8n and the service, localhost only, starts at login
bash scripts/install_n8n.sh --off
```

Install it from one folder only: a second copy would use the same service names and port.

The schedule rebuilds the example cards at 07:13 (Europe/Prague) and refreshes the assistant file. It does **not** send the summary and does not start the chat: that is the bot.

## When something goes wrong

| You see | Meaning | Do |
|---|---|---|
| `SEC has no ticker ...` | wrong symbol or not an SEC filer | check the spelling; non-US companies are often absent |
| `www.sec.gov needs a declared contact` | no `sec_contact.txt` | create it |
| `Download failed`, or in Russian "nothing was checked" | no internet or the source is down | try later; it does **not** mean there is no news |
| in Russian: "error, a source was not read" | one source failed, the others were read | read the line to see which |
| in Russian: "no Telegram settings" | no `.env` found | run the setup or give the right path after `--env` |
| in Russian: "another program already reads this bot" | two programs read the same bot | stop the other one |
| in Russian: "the picture was not drawn" | Google Chrome was not found | install it; the text is complete without it |
| in Russian: "share prices are not connected yet" | no price key | run `python3 scripts/price_key.py` |
| in Russian: "not all share prices arrived today" | the free daily limit, a wrong key or no internet | try tomorrow |
| in Russian: "the model is not available" | Codex is missing, signed out or out of its limit | use the card; try later |
| the bot is silent | window closed, computer asleep, or you wrote from another account | start it again |

## What it does not do

No news sites (Bloomberg, Reuters and the like are paid), no import of a real portfolio, no trading, no broker connection. Figures are not checked by a person against the report pages. It covers only companies that file with the SEC. The result is not investment advice.

Other research commands: `./run.sh` (screen, cards, one dated card, search test), `python3 invest.py daily`, `screen`, `eval --set holdout`, `card 886158 --date 2022-04-20`, `search 886158 "..."`, `ask 886158 "..." --llm codex`, `check-score`, `serve`. Add `--offline` to use saved SEC copies; they may be old.

---

By Yaroslav Mykolaienko. Built with AI coding agents.
