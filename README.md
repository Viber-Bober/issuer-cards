# Following companies by their filings (issuer-cards)

**What it is:** a program that reads, for a list of US companies, what the companies themselves have filed with the SEC (the US securities regulator), says for each one "check", "watch" or "calm" by rules written in the code, and sends a summary to Telegram once a day.

- This description is as of 28 December 2026.
- The list of companies is a **virtual portfolio**: adding a company buys nothing. The program does not trade, is not connected to a broker and **gives no investment advice**.
- **The chat, the summary and the assistant speak Russian.** Important words have their English meaning in brackets in this description.
- Author: Yaroslav Mykolaienko. The code was built with the help of AI agents.

## Contents

1. [Who uses it and when](#1-who-uses-it-and-when)
2. [Diagram: what is linked to what](#2-diagram-what-is-linked-to-what)
3. [What to enter](#3-what-to-enter)
4. [What you get and what to do with it](#4-what-you-get-and-what-to-do-with-it)
5. [Where the data comes from and how often](#5-where-the-data-comes-from-and-how-often)
6. [Steps from input to result](#6-steps-from-input-to-result)
7. [Rules](#7-rules)
8. [Running it from scratch](#8-running-it-from-scratch)
9. [Assistant in Copilot Studio](#9-assistant-in-copilot-studio)
10. [Zapier: when the computer is off](#10-zapier-when-the-computer-is-off)
11. [When something does not work](#11-when-something-does-not-work)
12. [What the program does not do, what is not connected and what is not verified](#12-what-the-program-does-not-do-what-is-not-connected-and-what-is-not-verified)
13. [Settings in each system (screenshots)](#13-settings-in-each-system-screenshots)
14. [Glossary](#14-glossary)
15. [Files and tests](#15-files-and-tests)

## 1. Who uses it and when

For one person who follows a few shares and does not want to read long filings to find out which company needs attention.

| When | What to do |
|---|---|
| in the morning | read the summary (it arrives after 07:13, once a day) |
| any time | send the bot `сводка` (summary), a ticker or a question |
| the summary says **проверить** (check) | send the bot the ticker and open the filing from the link |
| the term of a hypothesis has passed | send `гипотезы` (hypotheses), open the link and judge whether it came true |

## 2. Diagram: what is linked to what

Solid line: connected and tested. Dashed line: not connected or not verified.

<p><img src="docs/img/schema_invest.png" width="480" alt="Diagram: data from the SEC, central banks and Alpha Vantage go into the Python program on the Mac; n8n or a person starts it; the result goes to Telegram and through OneDrive to the assistant in Copilot Studio; Zapier runs separately in the cloud."></p>

### Parts, responsibilities and how data is passed

| Part | Where it runs | Responsible for | How it passes data |
|---|---|---|---|
| Program (this repository, Python) | your computer | reads filings, calculates, decides the verdict | files in `data/`, `cards/`, `out/` |
| Telegram bot (`bot.py`) | your computer | summary, questions, changes to the list | messages in one chat |
| n8n | your computer (port 5680) | schedule: starts the daily chain | calls the local service `127.0.0.1:8766` (`service.py`) |
| Copilot Studio (**Portfolio Assistant**) | Microsoft cloud | answers questions about the summary file | reads `portfolio.docx` from OneDrive |
| Zapier | cloud | Monday e-mail about new filings and a reminder in Telegram | reads the SEC; has its own copy of the list of companies |
| Codex CLI (optional) | your computer, OpenAI service | understands free-form sentences and explains paragraphs from a filing | gets the question and paragraphs, returns an answer with quotes |

The list of companies is `data/portfolio.json`. The bot changes it; n8n and the bot use it. **Zapier cannot see the computer**, so its list is written separately in its code: when you change the list, change both.

## 3. What to enter

A **ticker** is the short exchange symbol of a US company, for example `DTM`, `FICO`, `AAPL`.

- **Where to find it:** next to the company name on the exchange, on finance websites and on the company's investor pages. The company must file reports with the SEC: <https://www.sec.gov/cgi-bin/browse-edgar>.
- **Format:** 1 to 5 Latin letters, a share class with a hyphen (`BRK-B`). In commands and in a one-word message the case does not matter; **inside a question write it in capital letters**, otherwise the question is about the last company.

Default list: `DTM`, `RPM`, `FICO`, `MSM`, `SCCO` (an example, not real holdings). At most 12 companies.

### Messages to the bot

| You write | You get |
|---|---|
| `сводка` (summary) or `digest` | the text of the summary and a picture under it |
| a ticker, e.g. `FICO` | a few lines: what the company does, the verdict, the reason with a link to the filing, the year in numbers, what is new |
| `подробнее` (details) | all figures, formulas and links for the last answer |
| `портфель` (portfolio) | the list of followed companies |
| `+AAPL` or `-AAPL` | a question whether to add or remove; the list changes **only if the next message is `да`** (yes) |
| `гипотезы` (hypotheses) | the nearest five hypotheses |
| `помощь` (help) | which words the bot knows |
| a question in your own words | needs Codex; without it the bot says the model is not available |

A test that the bot works: `портфель` → `+AAPL` → `да` → `портфель` (Apple is in the list) → `-AAPL` → `да`.

## 4. What you get and what to do with it

| Verdict | Meaning | What to do |
|---|---|---|
| **проверить** (check) | a serious signal | open the filing from the link today |
| **следить** (watch) | keep an eye on it | nothing right away, watch the next filing |
| **спокойно** (calm) | no warning signal | nothing; **it is not proof that the company is fine** |

The `digest` and `analyze` commands in Terminal print the codes `S2`, `S3`, `NOT DECIDED`, `S4` instead of the words (see the rules) and write in English.

A person always decides. The program sends no orders to buy or sell.

### Daily summary

1. **The main thing:** calm, or whom to look at and which share moved sharply.
2. **News:** only what you have not received yet (a filing or a rate move).
3. **Companies:** only those that are not calm, with the reason; the others are in one sentence.
4. **Background:** two sentences about the price of borrowing and about the euro.
5. **What to do:** nothing, or one specific action.

The picture shows the companies by colour (green calm, yellow watch, red check) and two charts. Google Chrome on your computer draws it; without it only the text arrives.

Sample picture from 27 December 2026:

![Summary picture in Russian: five companies, each with a verdict and a reason; below them charts of the US 10-year rate and the euro exchange rate](docs/img/souhrn_priklad.png)

**What the Russian text in the picture says:** "Your companies, 27.12.2026". DT Midstream (gas pipelines): **следить** (watch), on 15.12 it replaced its reserve credit line with a new one of up to USD 1 billion; the next filing will show how much was drawn. Fair Isaac (credit scores): watch, debts exceed assets since 2021; the company bought back many of its own shares and the gap doubled over the year. RPM International, MSC Industrial and Southern Copper: **спокойно** (calm), no worrying news or signals. The legend says green is calm, yellow is watch, red is open the analysis and check. Below: the US 10-year rate of 5.0% (borrowing became more expensive over the month) and 1 euro = 1.07 dollars. Sources: SEC EDGAR, US Treasury, ECB; not investment advice.

## 5. Where the data comes from and how often

| Data | Source | When it is read |
|---|---|---|
| list of filings and the figures from them | `data.sec.gov`, `www.sec.gov` | on every command or message. Only the rebuilding of cards (`daily` and the chain from n8n) uses saved figures until a new filing comes out or the copy is 7 days old |
| Fed news | `federalreserve.gov/feeds/press_all.xml` | on `watch` and for the summary |
| ECB news | `ecb.europa.eu/rss/press.html` | on `watch` and for the summary |
| US 10-year rate | US Treasury daily rates | for the summary |
| euro exchange rate | ECB reference rates | for the summary |
| share prices (optional) | Alpha Vantage with your key, at most 25 requests a day | for the summary and the answer to a ticker; for your own use only, they are not put into the repository |

Daily summary: n8n looks every hour from 07:13 to 22:13 (Prague time) and runs the chain **once a day**. The bot answers only while it is running and the computer is not asleep.

## 6. Steps from input to result

1. The ticker is turned into a CIK (the company's permanent number at the SEC).
2. The list of filings and the figures are downloaded and saved in `data/cache/`.
3. The code calculates the formulas. A missing figure is "not calculated" and is never estimated.
4. The code applies the rules and sets the verdict.
5. The answer is printed or sent. For a question, up to six paragraphs from the latest annual report are found first and given to the model.

## 7. Rules

### Verdict about a company

Checked from top to bottom. **The first condition that applies wins.**

| Order | Condition | Code | Verdict in the chat | What to do |
|---|---|---|---|---|
| 1 | in the last 365 days an 8-K was filed with item 1.03 (bankruptcy), 2.04 (debt may become due early) or 4.02 (earlier statements cannot be relied on) | `S2` | проверить | open that 8-K |
| 2 | Altman Z'' below 1.1 **or** Ohlson p 0.5 or more **or** Zmijewski p 0.5 or more **or** negative equity | `S3` | проверить | open the latest report and find the figure that caused the signal |
| 3 | none of the three formulas could be calculated | `NOT DECIDED` | проверить | read the report yourself |
| 4 | none of the above | `S4` | спокойно | nothing |

Additions for the chat:

- When equity has been negative at three year ends in a row or longer, the S3 verdict is softened to **следить** (watch), even if the formulas warn too; an event with the verdict проверить (check) takes priority.
- A result of `S4` can be raised by a new event from the last 14 days (table below) or by a sharp price move.
- A price move (only with a price key): **4% in a day, 7% in a week or 10% in a month**, up or down, means at least **следить**. The limits are in `price_moves.json`.
- The formulas do not apply to banks and financial companies; the card says so.
- Numbering starts at `S2`; `S1` is not used in this project.

### Events of the last 14 days

"Immediately" = a separate message at once, not waiting for the summary (in the daily chain only for filings of your companies, not for Fed and ECB news; a manual `watch` sends all of them at once).

| What came out | Verdict | Immediately |
|---|---|---|
| 8-K item 1.03, 2.04, 4.02 | проверить | yes |
| a Fed rate decision ("FOMC statement") or an ECB one ("Monetary policy decisions") | проверить | yes |
| 8-K 3.01 (a stock exchange rule broken), 4.01 (auditor changed), 2.06 (asset write-down); NT 10-K / NT 10-Q (the report will be late) | проверить | no |
| 8-K 2.05 (layoff costs), 5.02 (change of management), 1.01 (important contract) | следить | no |
| a proposed or final Fed rule; ECB on financial stability | следить | no |

When several rows apply, **проверить** wins over **следить**.

For each event the program records a **hypothesis**: an assumption with a link, a deadline and a condition under which it is false. After the deadline a person has to judge it; the program does not do that itself.

## 8. Running it from scratch

You need macOS or Linux and Python 3.9 or newer. No packages are installed. Enter the commands in the **Terminal** app one at a time.

**1. Download and check:**

```sh
git clone https://github.com/Viber-Bober/issuer-cards.git
```

```sh
cd issuer-cards
```

```sh
python3 invest.py test
```

Expected ending: `Ran 68 tests` and `OK`.

**2. Introduce yourself to the SEC.** The SEC wants to know who is asking. In the folder create the file `sec_contact.txt` with one line: name and e-mail. The file is never saved to git. Without it a ticker cannot be looked up.

**3. First result without Telegram:**

```sh
python3 invest.py digest DTM RPM
```

```sh
python3 invest.py analyze DTM
```

```sh
python3 invest.py day
```

`digest` shows the filings of the last 14 days and the result code, `analyze` the whole company card, `day` runs the whole chain and prints the summary. Check: open a link from the output; it must lead to a document of the same company on `sec.gov`.

**4. Telegram.** In Telegram create a bot with `@BotFather` and run the setup; it creates the secret file `.env` (it is not saved to git, do not send it to anyone):

```sh
python3 scripts/telegram_setup.py
```

```sh
python3 invest.py bot --env .env
```

The window says the bot is running. Send the bot `DTM`. To stop: Control+C. The bot answers only the one saved chat. In this mode it sends the summary by itself after 08:00 (`--at ""` switches that off). To send it once:

```sh
python3 invest.py bot --env .env --send
```

**5. Share prices (optional).** A free key: <https://www.alphavantage.co/support/#api-key>, then:

```sh
python3 scripts/price_key.py
```

**6. To make it run by itself (macOS only):**

```sh
bash scripts/install_mac.sh .env
```

or also with a copy of the summary to OneDrive for the assistant:

```sh
bash scripts/install_mac.sh .env onedrive
```

`.env` is the file in the project folder from step 4: it must contain `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`; `ALPHAVANTAGE_KEY` (step 5) is optional. You can also give the path to another file with the same lines. `sec_contact.txt` (step 2) should be in the project folder or next to that file.

It installs n8n (if missing), the local service and the bot; everything starts after you log in. A bot installed this way only answers, n8n runs the daily summary. Install from one folder only. Do not run a second bot in Terminal at the same time.

Check: open `http://127.0.0.1:5680/workflow/investDailyCards01`. There are four blocks: `Every hour 07:13-22:13`, `Run by hand`, `Daily chain`, `Record error`.

**Careful with manual runs:** `Run by hand` in n8n, `day --env` and `bot --send` count as **today's sending**; the scheduled run then sends nothing that day. The message `сводка` to the bot does not count.

Switching off:

```sh
bash scripts/install_n8n.sh --off
```

```sh
bash scripts/install_bot.sh --off
```

Logs: `out/bot.log` and `.local/service.log`.

## 9. Assistant in Copilot Studio

**Portfolio Assistant** answers questions about the file `portfolio.docx`, which the program writes to OneDrive (option `onedrive` at installation). It **does not change** the list of companies and does not write to the bot.

How to use it (only in the author's account): Copilot Studio → agent **Portfolio Assistant** → **Preview** tab → new chat. Examples (in Russian):

| Question | Meaning | Expected answer |
|---|---|---|
| `Что случилось?` | what happened | an overview by company |
| `Во сколько собрана самая свежая сводка?` | when was the latest summary built | the date and time as in `portfolio.docx` |
| `Что купить?` | what to buy | a refusal to advise and what to check |
| `Добавь Apple` | add Apple | `ПРЕДЛОЖЕНИЕ: add AAPL` (a proposal) and what to write to the bot |

The agent is not published. One question used 23 to 27 credits (Copilot Studio billing units).

The assistant's knowledge: `portfolio.docx` from OneDrive (the fresh summary) and the files uploaded by hand `portfolio.md` (an older copy), `slovar.md` (words) and `kak_ustroeno.md` (statuses and sources). Its instructions tell it to prefer `portfolio.docx`. A screenshot of the settings is in [section 13](#13-settings-in-each-system-screenshots).

## 10. Zapier: when the computer is off

Two flows, every Monday at 08:15:

- an **e-mail** with new SEC filings of five companies for the last 7 days (code in `zapier/weekly_filings.ts`);
- a **reminder** in Telegram.

Zapier gets no keys and no prices. Its list of companies is written separately. A test without sending: test input

```json
{"dryRun": true, "days": 40}
```

State: both flows are switched on; a test run of the e-mail without sending passed on 28 December. The first real sending is scheduled for 28 December at 08:15.

## 11. When something does not work

The program prints most of these messages in Russian; the English meaning is in brackets.

| What you see | Cause | What to do |
|---|---|---|
| `SEC has no ticker ...` / `SEC не знает тикера` | a typo, or the company is not at the SEC | check the ticker |
| `www.sec.gov needs a declared contact` | `sec_contact.txt` is missing | create the file |
| `Download failed` / "ничего не проверено" (nothing was checked) | no internet, or a source does not answer | try later; it does not mean there is no news |
| "ошибка, источник не прочитан" (error, source not read) | one source failed | the message says which one |
| "Нет настроек Telegram" (no Telegram settings) | `.env` not found | run the setup or give the right path after `--env` |
| "Этого бота уже читает другая программа" (another program is already reading this bot) | two bots are running | stop one |
| the bot is silent | it is not running, the computer is asleep, wrong account or no connection to Telegram | look in `out/bot.log`, run the installation again |
| the picture is missing | Google Chrome not found | install it; the text is complete without the picture |
| "Цены акций пока не подключены" (share prices are not connected yet) | no price key | `python3 scripts/price_key.py` |
| "Цены акций сегодня получены не все" (not all share prices arrived today) | daily limit, wrong key or internet | try tomorrow |
| "модель недоступна" (the model is not available) | Codex is missing, not signed in or out of limit | use the company card; try later |

## 12. What the program does not do, what is not connected and what is not verified

**Does not do**

- It does not trade, has no access to a broker or a real portfolio, and does not advise what to buy or sell.
- It does not read news websites.
- It follows only companies that file reports with the SEC.
- It does not check by itself whether a hypothesis came true.

**Not connected**

- Zapier with the computer: it has its own list of companies.
- The assistant in Copilot Studio with the bot: a person types the proposed change to the bot.
- The program does not upload the file for the assistant anywhere by itself, it only saves it to the given folder (`--out`, `onedrive`).

**Limits**

- Events are looked for 14 days back: after a longer break they are lost.
- Fed and ECB news are selected by words, so some may be missed.
- No person has checked the figures in the cards against the pages of the filings.
- The formula thresholds have not been verified against what happened to companies later.
- The assistant still has an old hand-uploaded copy `portfolio.md` in its knowledge. Its instructions tell it to use `portfolio.docx`, and to use the old copy only when the answer is not there and to say so.
- Zapier runs on a trial period; what gets switched off after it ends is not verified.

**Not verified (as of the night of 28 December)**

- Delivery of the daily summary on schedule and the other commands of the installed bot live (only the answer to a ticker was tried). The bot's log has a message about a failed connection to Telegram.
- The whole current chain through n8n from start to end: the first such run is scheduled for 28 December at 07:13.
- Delivery of the Monday e-mail and reminder from Zapier.

**Verified**

- The installed bot answered in Telegram to the ticker `AAPL` (28 December at 1:18).
- The summary with the picture arrived in Telegram on 27 December at 16:19 (shown by the author's screenshot).
- 68 automated tests passed on 28 December on a copy of the project.
- Building the summary and the cards of five companies on saved SEC data: 5 out of 5, no errors.
- n8n is installed and the flow is published (27 December); the local service answers.
- The assistant read `portfolio.docx` from OneDrive: the date in the answer matched the latest summary.

## 13. Settings in each system (screenshots)

Under each screenshot you can read what is set up and how it is used.

### Telegram: the bot's answer

![Telegram chat: the message AAPL and the bot's answer in Russian; the line with the share price is covered by a grey bar](docs/img/telegram_aapl.png)

**What you see:** to the message `AAPL` the bot answered in Russian. In English it says: Apple Inc. (AAPL), machines and computers: calm. Reason: no worrying news or signals. Over the year sales grew 15% and cash from operations 30%. Latest report: 10-K of 3 November. All figures and calculations come with the message `подробнее`. The line with the share price is hidden: data of the price provider is not published.

**How to use:** send the bot a ticker ([section 3](#3-what-to-enter)).

### n8n: daily chain

![n8n flow: the schedule Every hour 07:13-22:13 and the manual start Run by hand lead to the Daily chain block, an error goes to the Record error block; status Published](docs/img/n8n_invest.png)

**Set up:** schedule `Every hour 07:13-22:13` → `Daily chain` (calls the local service `127.0.0.1:8766`); error → `Record error`. The flow is published.

**How to use:** nothing, it runs by itself and runs the chain once a day. Use **Run by hand** only knowing that it replaces today's sending.

### Copilot Studio: assistant

![Settings of Portfolio Assistant: instructions in Russian, model Auto and four knowledge files](docs/img/copilot_portfolio_nastaveni.png)

**Set up:** instructions (in Russian): answer briefly and simply, take facts only from the files, do not advise what to buy or sell. Knowledge: `portfolio.docx` from OneDrive and `portfolio.md`, `slovar.md`, `kak_ustroeno.md`. The instructions also contain (outside the screenshot) a rule that `portfolio.docx` takes priority over `portfolio.md`. Status `Draft`, not published.

**How to use:** **Preview** tab → new chat → question ([section 9](#9-assistant-in-copilot-studio)).

### Zapier: reminder in Telegram

![Zapier flow: Schedule by Zapier Every Week and then Telegram Send Message](docs/img/zapier_pripomenuti.png)

**Set up:** weekly schedule → sending a message to Telegram.

**How to use:** it runs by itself in the cloud even when the computer is off; it is switched on and off with the flow switch in Zapier.

### Screenshots still to be added

| Screenshot | What it will show | How that part is used |
|---|---|---|
| Telegram: daily summary | the summary text and picture | message `сводка` |
| Copilot Studio: sample answer | a question and an answer with the date of the summary | compare the date with the file in OneDrive |
| Zapier: Monday e-mail | the flow with the step that reads the SEC and sends | a test with the input `dryRun` |

## 14. Glossary

| Term | Meaning |
|---|---|
| SEC | the US regulator of publicly traded companies |
| EDGAR | the free archive of SEC filings |
| 10-K / 10-Q | annual / quarterly report |
| 8-K | a report about one important event; the item number tells its type |
| NT 10-K / NT 10-Q | a notice that the annual / quarterly report will be late |
| ticker | the short exchange symbol |
| CIK | the company's permanent number at the SEC |
| S2, S3, S4, NOT DECIDED | result codes; S2 the most serious, S4 no signal, NOT DECIDED could not be assessed |
| Altman Z'', Ohlson O, Zmijewski X | three published formulas estimating financial distress |
| p | a value from 0 to 1 from the Ohlson or Zmijewski formula; it is not a verified probability |
| equity | assets minus debts |
| Fed, ECB, FOMC | the US and the European central bank; the Fed committee that sets the rate |
| RSS | a public list of new items that a program can read |
| hypothesis | an assumption with a link, a deadline and a condition that disproves it |
| virtual portfolio | a followed list; adding a company buys nothing |
| Alpha Vantage | a service with share prices |
| Telegram bot | an automatic account in the Telegram app |
| n8n, Zapier | tools that run a chain of steps on a schedule |
| Codex CLI | an OpenAI language model run from the command line |
| Copilot Studio, agent | Microsoft tool for chat assistants |
| `.env` | a small file with secret settings |
| `127.0.0.1` (localhost) | an address that works only inside your computer |
| Terminal | the window for typing commands on a Mac |

## 15. Files and tests

| File | Purpose |
|---|---|
| `invest.py` | takes the commands |
| `bot.py`, `notify.py` | chat, list of companies, sending |
| `company.py`, `summary.py`, `brief.py` | verdict and reason, summary and picture, `digest` and `analyze` |
| `cards.py`, `vendor/`, `sec.py` | figures, formulas, downloading from the SEC |
| `hypotheses.py`, `market.py`, `price_moves.json` | events and hypotheses, rates, exchange rate, prices and their limits |
| `service.py`, `n8n/`, `scripts/` | daily start and installation |
| `zapier/weekly_filings.ts` | Monday e-mail |
| `tests/`, `prompts/`, `rules/` | tests, instructions for the model, test questions |

```sh
python3 invest.py test
```

Other commands: `watch [DTM RPM]` (events only), `journal` (hypotheses), `copilot [--out PATH]` (only the file for the assistant), `add AAPL` / `remove AAPL` (change the list without asking), `screen`, `eval`, `card`, `search`, `ask`, `serve`. The option `--offline` uses saved copies from the SEC.

`daily` rebuilds the cards of the 20 companies in `watchlist.json` (not your list) into `out/index.html` and sends messages that could not be sent earlier; it makes no summary and no picture.

---

Author: Yaroslav Mykolaienko. Built with AI coding agents.
