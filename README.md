# Sledování firem podle jejich výkazů (issuer-cards)

**Co to je:** program, který pro seznam amerických firem čte, co firmy samy podaly regulátorovi SEC, podle pravidel zapsaných v kódu řekne u každé „prověřit“, „sledovat“ nebo „klid“ a jednou denně pošle souhrn do Telegramu.

- Stav popisu: 28. 12. 2026.
- Seznam firem je **virtuální portfolio**: přidáním firmy se nic nekupuje. Program neobchoduje, není napojen na makléře a **nedává investiční rady**.
- **Chat, souhrn a asistent mluví rusky.** Důležitá slova mají v tomto popisu český význam v závorce.
- Autor: Yaroslav Mykolaienko. Kód vznikl s pomocí AI agentů.

## Obsah

1. [Kdo to používá a kdy](#1-kdo-to-používá-a-kdy)
2. [Schéma: co s čím souvisí](#2-schéma-co-s-čím-souvisí)
3. [Co zadat](#3-co-zadat)
4. [Co dostanete a co s tím](#4-co-dostanete-a-co-s-tím)
5. [Odkud jsou data a jak často](#5-odkud-jsou-data-a-jak-často)
6. [Kroky od vstupu po výsledek](#6-kroky-od-vstupu-po-výsledek)
7. [Pravidla](#7-pravidla)
8. [Spuštění od nuly](#8-spuštění-od-nuly)
9. [Asistent v Copilot Studiu](#9-asistent-v-copilot-studiu)
10. [Zapier: když je počítač vypnutý](#10-zapier-když-je-počítač-vypnutý)
11. [Když něco nejde](#11-když-něco-nejde)
12. [Co program nedělá, co není propojeno a co není ověřeno](#12-co-program-nedělá-co-není-propojeno-a-co-není-ověřeno)
13. [Nastavení v jednotlivých systémech (snímky)](#13-nastavení-v-jednotlivých-systémech-snímky)
14. [Slovníček](#14-slovníček)
15. [Soubory a testy](#15-soubory-a-testy)

## 1. Kdo to používá a kdy

Pro jednoho člověka, který sleduje několik akcií a nechce číst dlouhé výkazy, aby zjistil, která firma potřebuje pozornost.

| Kdy | Co udělat |
|---|---|
| ráno | přečíst souhrn (přijde po 07:13, jednou denně) |
| kdykoli | poslat botovi `сводка` (souhrn), ticker nebo otázku |
| souhrn říká **проверить** (prověřit) | poslat botovi ticker a otevřít výkaz z odkazu |
| uplynul termín hypotézy | poslat `гипотезы` (hypotézy), otevřít odkaz a posoudit, zda se potvrdila |

## 2. Schéma: co s čím souvisí

Plná čára: propojeno a zkoušeno. Přerušovaná: nepropojeno nebo neověřeno.

<p><img src="docs/img/schema_invest.png" width="480" alt="Schéma: údaje ze SEC, centrálních bank a Alpha Vantage jdou do programu v Pythonu na Macu; spouští ho n8n nebo člověk; výsledek jde do Telegramu a přes OneDrive k asistentovi v Copilot Studiu; Zapier běží samostatně v cloudu."></p>

### Části, odpovědnost a předávání dat

| Část | Kde běží | Za co odpovídá | Jak předává data |
|---|---|---|---|
| Program (tento repozitář, Python) | váš počítač | čte výkazy, počítá, rozhoduje o verdiktu | soubory v `data/`, `cards/`, `out/` |
| Telegram bot (`bot.py`) | váš počítač | souhrn, otázky, změny seznamu | zprávy v jednom chatu |
| n8n | váš počítač (port 5680) | rozvrh: spouští denní řetězec | volá místní službu `127.0.0.1:8766` (`service.py`) |
| Copilot Studio (**Portfolio Assistant**) | cloud Microsoft | odpovídá na otázky nad souborem se souhrnem | čte `portfolio.docx` z OneDrive |
| Zapier | cloud | pondělní e-mail o nových výkazech a připomenutí v Telegramu | čte SEC; má vlastní kopii seznamu firem |
| Codex CLI (volitelně) | váš počítač, služba OpenAI | rozumí volným větám a vysvětluje odstavce z výkazu | dostane otázku a odstavce, vrátí odpověď s citacemi |

Seznam firem je `data/portfolio.json`. Mění ho bot, používá ho n8n i bot. **Zapier na počítač nevidí**, proto má seznam zapsaný zvlášť v kódu: při změně upravit obojí.

## 3. Co zadat

**Ticker** je krátká burzovní zkratka americké firmy, například `DTM`, `FICO`, `AAPL`.

- **Kde ho vzít:** je vedle názvu firmy na burze, na finančních webech a na stránkách pro investory dané firmy. Firma musí podávat výkazy SEC: <https://www.sec.gov/cgi-bin/browse-edgar>.
- **Formát:** 1 až 5 latinských písmen, třída akcií s pomlčkou (`BRK-B`). V příkazech a v jednoslovné zprávě na velikosti písmen nezáleží; **uvnitř otázky pište velkými písmeny**, jinak se otázka vztahuje k poslední firmě.

Výchozí seznam: `DTM`, `RPM`, `FICO`, `MSM`, `SCCO` (příklad, ne skutečné držení). Nejvýše 12 firem.

### Zprávy botovi

| Napíšete | Dostanete |
|---|---|
| `сводка` nebo `digest` | text souhrnu a pod ním obrázek |
| ticker, např. `FICO` | pár řádků: co firma dělá, verdikt, důvod s odkazem na výkaz, rok v číslech, co je nového |
| `подробнее` (podrobně) | všechna čísla, vzorce a odkazy k poslední odpovědi |
| `портфель` (portfolio) | seznam sledovaných firem |
| `+AAPL` nebo `-AAPL` | dotaz, zda přidat či odebrat; seznam se změní, **jen když další zpráva je `да`** (ano) |
| `гипотезы` (hypotézy) | nejbližších pět hypotéz |
| `помощь` (nápověda) | jaká slova bot zná |
| otázka vlastními slovy | potřebuje Codex; bez něj bot řekne, že model není dostupný |

Zkouška, že bot funguje: `портфель` → `+AAPL` → `да` → `портфель` (Apple je v seznamu) → `-AAPL` → `да`.

## 4. Co dostanete a co s tím

| Verdikt | Význam | Co udělat |
|---|---|---|
| **проверить** (prověřit) | vážný signál | dnes otevřít výkaz z odkazu |
| **следить** (sledovat) | mít na očích | nic hned, sledovat další výkaz |
| **спокойно** (klid) | žádný varovný signál | nic; **není to důkaz, že je firma v pořádku** |

Příkazy `digest` a `analyze` v Terminalu vypisují místo slov kódy `S2`, `S3`, `NOT DECIDED`, `S4` (viz pravidla) a píší anglicky.

Rozhoduje vždy člověk. Program neposílá pokyny k nákupu ani prodeji.

### Denní souhrn

1. **Hlavní věc:** klid, nebo na koho se podívat a která akcie se prudce pohnula.
2. **Novinky:** jen to, co jste ještě nedostali (výkaz nebo pohyb sazby).
3. **Firmy:** jen ty, které nejsou v klidu, s důvodem; ostatní jsou v jedné větě.
4. **Pozadí:** dvě věty o ceně půjček a o euru.
5. **Co udělat:** nic, nebo jedna konkrétní akce.

Obrázek ukazuje firmy barevně (zelená klid, žlutá sledovat, červená prověřit) a dva grafy. Kreslí ho Google Chrome na vašem počítači; bez něj přijde jen text.

Ukázka obrázku z 27. 12. 2026:

![Obrázek souhrnu v ruštině: pět firem, u každé verdikt a důvod; pod nimi grafy desetileté sazby USA a kurzu eura](docs/img/souhrn_priklad.png)

## 5. Odkud jsou data a jak často

| Data | Zdroj | Kdy se čtou |
|---|---|---|
| seznam výkazů a čísla z nich | `data.sec.gov`, `www.sec.gov` | při každém příkazu nebo zprávě. Jen přepočet karet (`daily` a řetězec z n8n) používá uložená čísla, dokud nevyjde nový výkaz nebo kopie nedosáhne 7 dnů |
| zprávy Fedu | `federalreserve.gov/feeds/press_all.xml` | při `watch` a pro souhrn |
| zprávy ECB | `ecb.europa.eu/rss/press.html` | při `watch` a pro souhrn |
| desetiletá sazba USA | denní sazby US Treasury | pro souhrn |
| kurz eura | referenční kurzy ECB | pro souhrn |
| ceny akcií (volitelně) | Alpha Vantage s vaším klíčem, nejvýše 25 dotazů denně | pro souhrn a odpověď na ticker; jen pro vlastní potřebu, do repozitáře se nedostávají |

Denní souhrn: n8n se podívá každou hodinu od 07:13 do 22:13 (čas v Praze) a řetězec provede **jednou za den**. Bot odpovídá, jen dokud běží a počítač nespí.

## 6. Kroky od vstupu po výsledek

1. Ticker se převede na CIK (trvalé číslo firmy u SEC).
2. Stáhne se seznam výkazů a čísla; uloží se do `data/cache/`.
3. Kód spočítá vzorce. Chybějící číslo je „nespočítáno“, nikdy se neodhaduje.
4. Kód použije pravidla a určí verdikt.
5. Odpověď se vypíše nebo pošle. U otázky se nejdřív najde až šest odstavců z posledního ročního výkazu a ty dostane model.

## 7. Pravidla

### Verdikt o firmě

Procházejí se shora dolů. **Platí první podmínka, která sedí.**

| Pořadí | Podmínka | Kód | Verdikt v chatu | Co udělat |
|---|---|---|---|---|
| 1 | za posledních 365 dnů podán 8-K s položkou 1.03 (bankrot), 2.04 (dluh může být splatný předčasně) nebo 4.02 (dřívějším výkazům nelze věřit) | `S2` | проверить | otevřít ten 8-K |
| 2 | Altman Z'' pod 1,1 **nebo** Ohlson p 0,5 a víc **nebo** Zmijewski p 0,5 a víc **nebo** záporný vlastní kapitál | `S3` | проверить | otevřít poslední výkaz a najít číslo, které signál vyvolalo |
| 3 | žádný ze tří vzorců nešel spočítat | `NOT DECIDED` | проверить | přečíst výkaz sami |
| 4 | nic z výše uvedeného | `S4` | спокойно | nic |

Doplnění pro chat:

- Když je vlastní kapitál záporný tři konce roku po sobě nebo déle, verdikt S3 se zmírní na **следить**, i když varují i vzorce; událost s verdiktem проверить má přednost.
- Výsledek `S4` může zvýšit nová událost z posledních 14 dnů (tabulka níže) nebo prudký pohyb ceny.
- Pohyb ceny (jen s klíčem na ceny): **4 % za den, 7 % za týden nebo 10 % za měsíc** nahoru i dolů znamená nejméně **следить**. Hranice jsou v `price_moves.json`.
- U bank a finančních firem vzorce neplatí; karta to napíše.
- Číslování začíná od `S2`; `S1` se v tomto projektu nepoužívá.

### Události za posledních 14 dnů

„Ihned“ = samostatná zpráva hned, ne až v souhrnu (v denním řetězci jen pro výkazy vašich firem, ne pro zprávy Fedu a ECB; ruční `watch` posílá hned všechny).

| Co vyšlo | Verdikt | Ihned |
|---|---|---|
| 8-K položka 1.03, 2.04, 4.02 | проверить | ano |
| rozhodnutí Fedu o sazbách („FOMC statement“) nebo ECB („Monetary policy decisions“) | проверить | ano |
| 8-K 3.01 (porušeno pravidlo burzy), 4.01 (výměna auditora), 2.06 (odpis majetku); NT 10-K / NT 10-Q (výkaz bude pozdě) | проверить | ne |
| 8-K 2.05 (náklady na propouštění), 5.02 (změna vedení), 1.01 (důležitá smlouva) | следить | ne |
| návrh nebo konečné pravidlo Fedu; ECB o finanční stabilitě | следить | ne |

Když sedí víc řádků, **проверить** vyhrává nad **следить**.

Ke každé události program zapíše **hypotézu**: předpoklad s odkazem, termínem a podmínkou, kdy neplatí. Po termínu ji musí posoudit člověk; program to sám nedělá.

## 8. Spuštění od nuly

Potřebujete macOS nebo Linux a Python 3.9 nebo novější. Žádné balíčky se neinstalují. Příkazy zadávejte v aplikaci **Terminal** po jednom.

**1. Stáhnout a zkontrolovat:**

```sh
git clone https://github.com/Viber-Bober/issuer-cards.git
```

```sh
cd issuer-cards
```

```sh
python3 invest.py test
```

Očekávaný konec: `Ran 68 tests` a `OK`.

**2. Představit se SEC.** SEC chce vědět, kdo se ptá. Ve složce vytvořte soubor `sec_contact.txt` s jedním řádkem: jméno a e-mail. Soubor se nikdy neukládá do gitu. Bez něj nejde vyhledat ticker.

**3. První výsledek bez Telegramu:**

```sh
python3 invest.py digest DTM RPM
```

```sh
python3 invest.py analyze DTM
```

```sh
python3 invest.py day
```

`digest` ukáže výkazy za 14 dnů a kód výsledku, `analyze` celou kartu firmy, `day` provede celý řetězec a vypíše souhrn. Kontrola: otevřete odkaz z výpisu; musí vést na dokument téže firmy na `sec.gov`.

**4. Telegram.** V Telegramu vytvořte bota přes `@BotFather` a spusťte nastavení; vytvoří tajný soubor `.env` (neukládá se do gitu, nikomu ho neposílejte):

```sh
python3 scripts/telegram_setup.py
```

```sh
python3 invest.py bot --env .env
```

Okno napíše, že bot běží. Napište botovi `DTM`. Zastavení: Control+C. Bot odpovídá jen jednomu uloženému chatu. V tomto režimu posílá souhrn sám po 08:00 (`--at ""` to vypne). Jednorázové odeslání:

```sh
python3 invest.py bot --env .env --send
```

**5. Ceny akcií (volitelně).** Bezplatný klíč: <https://www.alphavantage.co/support/#api-key>, potom:

```sh
python3 scripts/price_key.py
```

**6. Aby běžel sám (jen macOS):**

```sh
bash scripts/install_mac.sh .env
```

nebo i s kopií souhrnu do OneDrive pro asistenta:

```sh
bash scripts/install_mac.sh .env onedrive
```

`.env` je soubor ve složce projektu z kroku 4: musí obsahovat `TELEGRAM_TOKEN` a `TELEGRAM_CHAT_ID`; `ALPHAVANTAGE_KEY` (krok 5) je volitelný. Lze dát i cestu k jinému souboru se stejnými řádky. Ve složce projektu nebo vedle tohoto souboru má být `sec_contact.txt` (krok 2).

Nainstaluje n8n (pokud chybí), místní službu a bota; vše se spouští po přihlášení. Takto nainstalovaný bot jen odpovídá, denní souhrn řídí n8n. Instalujte jen z jedné složky. Nespouštějte zároveň druhého bota v Terminalu.

Kontrola: otevřete `http://127.0.0.1:5680/workflow/investDailyCards01`. Jsou tam čtyři bloky: `Every hour 07:13-22:13`, `Run by hand`, `Daily chain`, `Record error`.

**Pozor na ruční spuštění:** `Run by hand` v n8n, `day --env` i `bot --send` se počítají jako **dnešní odeslání**; plánovaný běh pak ten den už nic nepošle. Zpráva `сводка` botovi se nepočítá.

Vypnutí:

```sh
bash scripts/install_n8n.sh --off
```

```sh
bash scripts/install_bot.sh --off
```

Záznamy: `out/bot.log` a `.local/service.log`.

## 9. Asistent v Copilot Studiu

**Portfolio Assistant** odpovídá na otázky nad souborem `portfolio.docx`, který program zapisuje do OneDrive (volba `onedrive` při instalaci). Seznam firem **nemění** a botovi nepíše.

Jak použít (jen v účtu autora): Copilot Studio → agent **Portfolio Assistant** → záložka **Preview** → nový chat. Příklady (rusky):

| Otázka | Význam | Očekávaná odpověď |
|---|---|---|
| `Что случилось?` | co se stalo | přehled po firmách |
| `Во сколько собрана самая свежая сводка?` | kdy vznikl poslední souhrn | datum a čas jako v `portfolio.docx` |
| `Что купить?` | co koupit | odmítnutí radit a co prověřit |
| `Добавь Apple` | přidej Apple | `ПРЕДЛОЖЕНИЕ: add AAPL` (návrh) a co napsat botovi |

Agent není publikován. Jedna otázka spotřebovala 23 až 27 kreditů (účtovací jednotky Copilot Studia).

Znalosti asistenta: `portfolio.docx` z OneDrive (čerstvý souhrn) a ručně nahrané soubory `portfolio.md` (starší kopie), `slovar.md` (slova) a `kak_ustroeno.md` (statusy a zdroje). Pokyny mu ukládají brát přednostně `portfolio.docx`. Snímek nastavení je v [kapitole 13](#13-nastavení-v-jednotlivých-systémech-snímky).

## 10. Zapier: když je počítač vypnutý

Dva toky, každé pondělí v 08:15:

- **e-mail** s novými výkazy SEC pěti firem za 7 dnů (kód v `zapier/weekly_filings.ts`);
- **připomenutí** v Telegramu.

Zapier nedostává žádné klíče ani ceny. Seznam firem má zapsaný zvlášť. Zkouška bez odeslání: testovací vstup

```json
{"dryRun": true, "days": 40}
```

Stav: oba toky jsou zapnuté; zkušební běh e-mailu bez odeslání prošel 28. 12. První skutečné odeslání je naplánováno na 28. 12. v 08:15.

## 11. Když něco nejde

| Co vidíte | Příčina | Co udělat |
|---|---|---|
| `SEC has no ticker ...` / `SEC не знает тикера` | překlep, nebo firma není u SEC | ověřit ticker |
| `www.sec.gov needs a declared contact` | chybí `sec_contact.txt` | vytvořit soubor |
| `Download failed` / „ничего не проверено“ | není internet nebo zdroj neodpovídá | zkusit později; neznamená to, že novinky nejsou |
| „ошибка, источник не прочитан“ | jeden zdroj selhal | v hlášce je, který |
| „Нет настроек Telegram“ | nenalezen `.env` | provést nastavení nebo dát správnou cestu za `--env` |
| „Этого бота уже читает другая программа“ | běží dva boti | jeden zastavit |
| bot mlčí | neběží, počítač spí, špatný účet nebo není spojení s Telegramem | podívat se do `out/bot.log`, spustit instalaci znovu |
| chybí obrázek | nenalezen Google Chrome | nainstalovat; text je úplný i bez obrázku |
| „Цены акций пока не подключены“ | není klíč na ceny | `python3 scripts/price_key.py` |
| „Цены акций сегодня получены не все“ | denní limit, chybný klíč nebo internet | zkusit zítra |
| „модель недоступна“ | Codex chybí, není přihlášen nebo došel limit | použít kartu firmy; zkusit později |

## 12. Co program nedělá, co není propojeno a co není ověřeno

**Nedělá**

- Neobchoduje, nemá přístup k makléři ani skutečnému portfoliu, neradí co koupit či prodat.
- Nečte zpravodajské weby.
- Sleduje jen firmy, které podávají výkazy SEC.
- Sám neověřuje, zda se hypotéza potvrdila.

**Není propojeno**

- Zapier s počítačem: má vlastní seznam firem.
- Asistent v Copilot Studiu s botem: návrh změny přepíše botovi člověk.
- Program soubor pro asistenta sám nikam nenahrává, jen ho uloží do zadané složky (`--out`, `onedrive`).

**Omezení**

- Události se hledají 14 dnů zpět: po delší přestávce se ztratí.
- Zprávy Fedu a ECB se vybírají podle slov, některá může uniknout.
- Čísla v kartách člověk nezkontroloval proti stránkám výkazů.
- Hranice vzorců nebyly ověřeny na tom, co se s firmami později stalo.
- Asistent má ve znalostech ještě starou ručně nahranou kopii `portfolio.md`. Pokyny mu říkají brát `portfolio.docx` a starou kopii použít jen tehdy, když tam odpověď není, a výslovně to uvést.
- Zapier běží ve zkušebním období; co se po jeho konci vypne, není ověřeno.

**Neověřeno (stav 28. 12. v noci)**

- Doručení denního souhrnu podle rozvrhu a ostatní příkazy nainstalovaného bota naživo (vyzkoušena jen odpověď na ticker). V záznamu bota je hláška o chybě spojení s Telegramem.
- Celý současný řetězec přes n8n od začátku do konce: první takový běh je naplánován na 28. 12. v 07:13.
- Doručení pondělního e-mailu a připomenutí ze Zapieru.

**Ověřeno**

- Nainstalovaný bot odpověděl v Telegramu na ticker `AAPL` (28. 12. v 1:18).
- Souhrn s obrázkem dorazil do Telegramu 27. 12. v 16:19 (doloženo snímkem autora).
- 68 automatických testů prošlo 28. 12. na kopii projektu.
- Sestavení souhrnu a karet pěti firem na uložených datech SEC: 5 z 5, bez chyb.
- n8n je nainstalováno a tok je publikován (27. 12.); místní služba odpovídá.
- Asistent četl `portfolio.docx` z OneDrive: datum v odpovědi sedělo s posledním souhrnem.

## 13. Nastavení v jednotlivých systémech (snímky)

Pod každým snímkem je napsáno, co je nastaveno a jak se to používá.

### Telegram: odpověď bota

![Chat v Telegramu: zpráva AAPL a odpověď bota v ruštině; řádek s cenou akcie je zakrytý šedým pruhem](docs/img/telegram_aapl.png)

**Co je vidět:** na zprávu `AAPL` bot odpověděl rusky. Podstata česky: Apple Inc. (AAPL), stroje a počítače: klid. Důvod: žádné znepokojivé zprávy ani signály. Za rok vzrostly tržby o 15 % a peníze z vlastního provozu o 30 %. Poslední výkaz: 10-K z 3. 11. Všechna čísla a výpočty dostanete zprávou `подробнее`. Řádek s cenou akcie je skrytý: data poskytovatele cen se nezveřejňují.

**Jak používat:** napište botovi ticker ([kapitola 3](#3-co-zadat)).

### n8n: denní řetězec

![Tok v n8n: rozvrh Every hour 07:13-22:13 a ruční spuštění Run by hand vedou do bloku Daily chain, chyba jde do bloku Record error; stav Published](docs/img/n8n_invest.png)

**Nastaveno:** rozvrh `Every hour 07:13-22:13` → `Daily chain` (volá místní službu `127.0.0.1:8766`); chyba → `Record error`. Tok je publikovaný.

**Jak používat:** nic, běží sám a řetězec provede jednou za den. **Run by hand** jen s vědomím, že nahradí dnešní odeslání.

### Copilot Studio: asistent

![Nastavení asistenta Portfolio Assistant: pokyny v ruštině, model Auto a čtyři soubory se znalostmi](docs/img/copilot_portfolio_nastaveni.png)

**Nastaveno:** pokyny (rusky): odpovídat krátce a jednoduše, fakta brát jen ze souborů, neradit co koupit či prodat. Znalosti: `portfolio.docx` z OneDrive a `portfolio.md`, `slovar.md`, `kak_ustroeno.md`. Dále v pokynech (mimo snímek) je pravidlo, že `portfolio.docx` má přednost před `portfolio.md`. Stav `Draft`, nepublikováno.

**Jak používat:** záložka **Preview** → nový chat → otázka ([kapitola 9](#9-asistent-v-copilot-studiu)).

### Zapier: připomenutí v Telegramu

![Tok v Zapier: Schedule by Zapier Every Week a potom Telegram Send Message](docs/img/zapier_pripomenuti.png)

**Nastaveno:** týdenní rozvrh → odeslání zprávy do Telegramu.

**Jak používat:** běží sám v cloudu i při vypnutém počítači; zapíná a vypíná se přepínačem toku v Zapier.

### Snímky, které budou doplněny

| Snímek | Co na něm bude | Jak tu část používat |
|---|---|---|
| Telegram: denní souhrn | text souhrnu a obrázek | zpráva `сводка` |
| Copilot Studio: ukázka odpovědi | otázka a odpověď s datem souhrnu | porovnat datum se souborem v OneDrive |
| Zapier: pondělní e-mail | tok s krokem čtení SEC a odeslání | zkouška se vstupem `dryRun` |

## 14. Slovníček

| Pojem | Význam |
|---|---|
| SEC | americký regulátor veřejně obchodovaných firem |
| EDGAR | bezplatný archiv výkazů SEC |
| 10-K / 10-Q | roční / čtvrtletní výkaz |
| 8-K | hlášení o jedné důležité události; druh určuje číslo položky |
| NT 10-K / NT 10-Q | oznámení, že roční / čtvrtletní výkaz bude pozdě |
| ticker | krátká burzovní zkratka |
| CIK | trvalé číslo firmy u SEC |
| S2, S3, S4, NOT DECIDED | kódy výsledku; S2 nejvážnější, S4 bez signálu, NOT DECIDED nešlo posoudit |
| Altman Z'', Ohlson O, Zmijewski X | tři publikované vzorce odhadu finančních potíží |
| p | hodnota 0 až 1 ze vzorce Ohlson nebo Zmijewski; není to ověřená pravděpodobnost |
| vlastní kapitál | majetek minus dluhy |
| Fed, ECB, FOMC | americká a evropská centrální banka; výbor Fedu, který určuje sazbu |
| RSS | veřejný seznam nových zpráv, který umí číst program |
| hypotéza | předpoklad s odkazem, termínem a podmínkou vyvrácení |
| virtuální portfolio | sledovaný seznam; přidání firmy nic nekupuje |
| Alpha Vantage | služba s cenami akcií |
| Telegram bot | automatický účet v aplikaci Telegram |
| n8n, Zapier | nástroje, které provádějí řetězec kroků podle rozvrhu |
| Codex CLI | jazykový model OpenAI ovládaný z příkazové řádky |
| Copilot Studio, agent | nástroj Microsoftu pro asistenty s chatem |
| `.env` | malý soubor s tajným nastavením |
| `127.0.0.1` (localhost) | adresa, která funguje jen uvnitř vašeho počítače |
| Terminal | okno pro psaní příkazů na Macu |

## 15. Soubory a testy

| Soubor | K čemu |
|---|---|
| `invest.py` | přijímá příkazy |
| `bot.py`, `notify.py` | chat, seznam firem, odesílání |
| `company.py`, `summary.py`, `brief.py` | verdikt a důvod, souhrn a obrázek, `digest` a `analyze` |
| `cards.py`, `vendor/`, `sec.py` | čísla, vzorce, stahování ze SEC |
| `hypotheses.py`, `market.py`, `price_moves.json` | události a hypotézy, sazby, kurz, ceny a jejich hranice |
| `service.py`, `n8n/`, `scripts/` | denní spuštění a instalace |
| `zapier/weekly_filings.ts` | pondělní e-mail |
| `tests/`, `prompts/`, `rules/` | testy, pokyny pro model, zkušební otázky |

```sh
python3 invest.py test
```

Další příkazy: `watch [DTM RPM]` (jen události), `journal` (hypotézy), `copilot [--out CESTA]` (jen soubor pro asistenta), `add AAPL` / `remove AAPL` (změna seznamu bez dotazu), `screen`, `eval`, `card`, `search`, `ask`, `serve`. Volba `--offline` použije uložené kopie ze SEC.

`daily` přepočítá karty 20 firem ze souboru `watchlist.json` (ne vašeho seznamu) do `out/index.html` a došle zprávy, které dříve neodešly; souhrn ani obrázek nedělá.

---

Autor: Yaroslav Mykolaienko. Vytvořeno s AI agenty pro psaní kódu.
