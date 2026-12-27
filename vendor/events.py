import re
from html.parser import HTMLParser
from datetime import date
import sec

labels = {'1.03':'Bankruptcy or receivership','2.04':'Debt acceleration trigger','2.05':'Exit costs',
 '2.06':'Impairments','3.01':'Listing notice','4.02':'Non-reliance on statements','5.02':'Leadership change',
 '2.02':'Results','1.01':'Material agreement','1.02':'Agreement terminated','2.03':'New obligation',
 '3.02':'Unregistered sale','3.03':'Rights changed','5.07':'Vote','5.05':'Ethics code',
 '5.03':'Charter or fiscal year change','7.01':'Regulation FD','8.01':'Other events','9.01':'Exhibits'}
priority = list(labels)[:9]

class Text(HTMLParser):
    hidden = 0
    def handle_starttag(self,tag,attrs):
        self.hidden += tag in ('script','style','ix:header','head')
    def handle_endtag(self,tag):
        self.hidden = max(0,self.hidden-int(tag in ('script','style','ix:header','head')))
    def handle_data(self,data):
        if not self.hidden:
            self.parts.append(data)

def timeline(source,cik,cutoff,offline):
    d = date.fromisoformat(cutoff)
    try:
        start = d.replace(year=d.year-3)
    except ValueError:
        start = d.replace(year=d.year-3,day=28)
    rows = []
    r = source['filings']['recent']
    for i,form in enumerate(r['form']):
        filed = r['filingDate'][i]
        if form!='8-K' or not start.isoformat()<=filed<=cutoff:
            continue
        acc = r['accessionNumber'][i]
        codes = re.findall(r'\d\.\d\d',r['items'][i])
        rows.append(dict(id='E'+acc,filed=filed,items={k:labels.get(k,'Other') for k in codes},
                    url=sec.archive(cik,acc)+r['primaryDocument'][i]))
    rows.sort(key=lambda e:e['filed'],reverse=True)
    rank = lambda e:min((priority.index(k) for k in e['items'] if k in priority),default=99)
    for e in sorted(rows,key=rank)[:6]:
        if rank(e)==99:
            break
        data = sec.get(e['url'],offline)
        if data:
            parser = Text()
            parser.parts = []
            parser.feed(data.decode('utf8','replace'))
            e['text'] = ' '.join(' '.join(parser.parts).split())[:6000]
    return rows
