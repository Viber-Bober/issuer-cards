import { defineDurable } from '@zapier/zapier-durable';
import { createZapierSdk } from '@zapier/zapier-sdk';

// Invest project, cloud part. Once a week it e-mails the new SEC filings of the virtual portfolio,
// so the news arrives even when the Mac is off. Everything else (figures, prices, Telegram) stays on the Mac.
// No keys, no prices, no advice. Test input: {"dryRun": true, "days": 40} builds the letter without sending it.
const sdk = createZapierSdk();
const OWNER_EMAIL = 'you@example.com';   // your address; the published copy in Zapier has the real one
// Copy of the list the bot uses on the Mac (data/portfolio.json). Change both together.
const COMPANIES: string[][] = [
  ['DTM', '0001842022', 'DT Midstream', 'газопроводы'],
  ['RPM', '0000110621', 'RPM International', 'краски и герметики'],
  ['FICO', '0000814547', 'Fair Isaac', 'кредитные оценки'],
  ['MSM', '0001003078', 'MSC Industrial', 'инструмент для заводов'],
  ['SCCO', '0001001838', 'Southern Copper', 'медь'],
];
// Same phrases as company.py on the Mac, the most serious first.
const EVENTS: string[][] = [
  ['1.03', 'объявила о банкротстве или внешнем управлении - это серьезная тревога'],
  ['4.02', 'сообщила, что прошлой отчетности нельзя доверять - старые цифры могут измениться'],
  ['2.04', 'сообщила, что долг могут потребовать раньше срока - важно, хватит ли денег'],
  ['3.01', 'получила предупреждение от биржи - акции могут снять с торгов'],
  ['4.01', 'сменила аудитора - стоит узнать почему'],
  ['2.06', 'списала часть стоимости имущества - прибыль будет меньше'],
  ['NT 10-K', 'не сдала вовремя годовой отчет - это тревожный знак'],
  ['NT 10-Q', 'не сдала вовремя квартальный отчет - это тревожный знак'],
  ['2.05', 'объявила сокращения - будут разовые расходы'],
  ['2.01', 'купила или продала крупную часть бизнеса - компания меняется'],
  ['1.01', 'заключила крупный договор - не тревога'],
  ['2.03', 'взяла на себя новый долг - долгов стало больше'],
  ['1.02', 'расторгла крупный договор - важно, чем его заменят'],
  ['5.02', 'сменила кого-то из руководителей - не тревога'],
  ['10-K', 'выпустила годовой отчет - свежие цифры'],
  ['10-Q', 'выпустила квартальный отчет - свежие цифры'],
  ['2.02', 'объявила итоги квартала - свежие цифры'],
  ['5.07', 'провела голосование акционеров - обычное событие'],
];

function day(offset: number): string {
  return new Date(Date.now() - offset * 86400000).toLocaleDateString('sv-SE', { timeZone: 'Europe/Prague' });
}

async function filings(cik: string, since: string): Promise<any[]> {
  const r: any = await sdk.fetch('https://data.sec.gov/submissions/CIK' + cik + '.json', {
    method: 'GET',
    headers: { 'User-Agent': 'issuer-cards weekly filing watcher', Accept: 'application/json' },
  });
  if (!r.ok) throw new Error('SEC ' + r.status);
  const recent: any = (await r.json()).filings.recent;
  const out: any[] = [];
  recent.form.forEach((form: string, i: number) => {
    const base = form.replace('/A', '');
    const filed: string = recent.filingDate[i];
    if (filed < since || !['8-K', '10-K', '10-Q', 'NT 10-K', 'NT 10-Q'].includes(base)) return;
    const codes: string[] = base === '8-K' ? String(recent.items[i] || '').split(',') : [base];
    const known = EVENTS.filter((e) => codes.includes(e[0]));
    const what = known.length ? known.map((e) => e[1]).join('; ') : 'прочее сообщение компании';
    const rank = known.length ? EVENTS.indexOf(known[0]) : EVENTS.length;
    out.push({
      filed, rank, what: what + (form.endsWith('/A') ? ' (исправление)' : ''),
      link: 'https://www.sec.gov/Archives/edgar/data/' + Number(cik) + '/' + recent.accessionNumber[i].split('-').join('') + '/' + recent.primaryDocument[i],
    });
  });
  return out.sort((a, b) => a.rank - b.rank);
}

export default defineDurable({
  name: 'weekly-sec-filings-email',
  run: async (ctx, input: any) => {
    const letter: any = await ctx.step({
      name: 'read-sec-filings',
      maxAttempts: 2,
      run: async () => {
        const days = Number(input?.days) || 7;
        const since = day(days);
        const firms: any[] = [];
        for (const [ticker, cik, name, business] of COMPANIES) {
          try {
            firms.push({ ticker, name, business, docs: await filings(cik, since) });
          } catch (e: any) {
            firms.push({ ticker, name, business, docs: [], failed: String(e?.message ?? e).slice(0, 80) });
          }
        }
        const news = firms.filter((f) => f.docs.length).sort((a, b) => a.docs[0].rank - b.docs[0].rank);
        const quiet = firms.filter((f) => !f.docs.length && !f.failed);
        const failed = firms.filter((f) => f.failed);
        const called = (f: any) => f.name + ' (' + f.business + ')';
        const short = (d: string) => d.slice(8, 10) + '.' + d.slice(5, 7);
        let head = news.length ? 'за ' + days + ' дней отчеты подали: ' + news.map((f) => f.name).join(', ') + '.'
          : 'за ' + days + ' дней новых отчетов нет.';
        if (failed.length === firms.length) head = 'проверка не прошла, SEC не ответил. Это не значит, что новостей нет.';
        const lines = ['Главное: ' + head, ''];
        for (const f of news) {
          lines.push(called(f) + ', ' + f.ticker);
          for (const d of f.docs.slice(0, 5)) lines.push('- ' + short(d.filed) + ': ' + d.what, '  ' + d.link);
          lines.push('');
        }
        if (quiet.length) lines.push('Проверены, новых отчетов нет: ' + quiet.map(called).join('; ') + '.', '');
        if (failed.length && failed.length < firms.length) lines.push('Не прочитаны: ' + failed.map(called).join('; ') + '.', '');
        lines.push('Что сделать: ' + (news.length ? 'открыть ссылку, если компания интересна; разбор с цифрами - напиши боту тикер.' : 'ничего.'),
          '', 'Письмо шлет Zapier из облака по понедельникам, даже когда компьютер выключен. Не инвестиционный совет.');
        const subject = failed.length === firms.length ? 'Портфель за неделю: проверка не прошла'
          : news.length ? 'Портфель за неделю: новые отчеты у ' + news.length + ' из ' + firms.length + ' компаний'
          : 'Портфель за неделю: новых отчетов нет';
        return { subject, body: lines.join('\n'), failed: failed.map((f) => f.ticker + ' ' + f.failed) };
      },
    });

    if (input?.dryRun) return { sent: false, subject: letter.subject, body: letter.body, failed: letter.failed };

    await ctx.step({
      name: 'email-owner',
      maxAttempts: 1,
      run: async () => {
        await sdk.runAction({
          appKey: 'ZapierMailCLIAPI',
          actionType: 'write',
          actionKey: 'outbound',
          inputs: { to: OWNER_EMAIL, subject: letter.subject, body: letter.body, from_name: 'Issuer cards' },
        });
        return { sent: true };
      },
    });

    return { sent: true, subject: letter.subject, failed: letter.failed };
  },
});

