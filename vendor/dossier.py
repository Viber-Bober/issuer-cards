import json
from html import escape
import models, facts, metrics, events, signals, literature, check, sec
from model import Model

def build(db,ticker,cutoff,source,submissions,mode=None,context=True):
    cik = sec.CONFIG[ticker]
    first,changes = facts.load(db,source,cutoff)
    ms = metrics.compute(first)
    scores = models.annual(ms)+[models.cusum(first)]
    bank = 6000<=int(submissions.get('sic') or 0)<=6999
    warning = 'Partial: bank/financial firm; these formulas do not apply' if bank else ''
    used = {i for m in ms+scores for i in m['ids']}
    fs = [f for f in first if f['id'] in used]
    for f in fs:
        f['url'] = sec.archive(cik,f['accn'])+f['accn']+'-index.htm'
    cards = literature.cards(cutoff) if context else []
    ss = signals.compute(ms,cards)
    models.gates(ms,scores,ss,first,cutoff,bank)
    es = events.timeline(submissions,cik,cutoff,True)
    rejected,analysis = [],{}
    records = {r['id']:r for r in ms+ss+es+fs}
    def accept(s):
        why = check.reason(s,records,cutoff)
        if why:
            rejected.append(dict(sentence=s,reason=why))
            return None
        return {k:s[k] for k in ('text','ids')}
    if mode:
        model = Model(ticker,cutoff,mode)
        docs = [e for e in es if e.get('text')]
        if docs:
            for a in model.ask('reader',docs):
                key,q = a.get('event_id'),a.get('quote')
                e = records.get(key,{})
                if not isinstance(q,str) or not q.strip() or q not in e.get('text',''):
                    rejected.append(dict(sentence=a,reason='unverified quote'))
                    continue
                for field in ('what','company_reason'):
                    if a.get(field):
                        s = accept(dict(text=a[field]+' '+q,ids=[key],quote=q))
                        if s:
                            e[field] = a[field]
                            e['quote'] = q
    if mode:
        clean_events = [{k:v for k,v in e.items() if k!='text'} for e in es]
        response = model.ask('analyst',dict(cutoff=cutoff,records=ms+ss+clean_events))
        for group in ('summary','drivers','good','bad','unclear','unknowns','scenarios'):
            analysis[group] = []
            for item in response.get(group,[]):
                if group=='scenarios':
                    clean = {k:accept(item.get(k)) for k in ('name','condition','confirm','refute')}
                    if not all(clean.values()):
                        continue
                else:
                    clean = accept(item)
                    if not clean:
                        continue
                    if group=='drivers':
                        if item.get('level') not in ('arithmetic','company','hypothesis'):
                            rejected.append(dict(sentence=item,reason='invalid level'))
                            continue
                        clean['level'] = item['level']
                analysis[group].append(clean)
    return dict(warning=warning,models=scores,peers=models.peers(ms) if context else {},ticker=ticker,cutoff=cutoff,facts=fs,restatements=[x for x in changes if x['original'] in used],
                metrics=ms,signals=ss,events=es,cards=cards,analysis=analysis,rejected=rejected)

def render(d):
    h = ['<!doctype html><meta charset=utf-8><title>Filing Analyst</title><style>body{max-width:980px;margin:auto;padding:2em;font:16px/1.5 system-ui;color:#183636}table{width:100%;border-collapse:collapse}td,th{padding:.35em;text-align:left;border-bottom:1px solid #ddd}a{color:#126454}small{color:#536766}h2{border-top:2px solid teal;padding-top:1em}:target{background:#fff4ba}</style>',
         f"<strong>{d['warning']}</strong><h1>{d['ticker']} as of {d['cutoff']}</h1>Source: SEC EDGAR. Not investment advice."]
    add = h.append
    def refs(ids):
        return ' '.join(f'<a href="#{escape(i)}">{escape(i)}</a>' for i in ids)
    def line(s):
        return escape(s['text'])+' <small>'+refs(s['ids'])+'</small>'
    def group(k):
        rows = d['analysis'].get(k,[])
        for s in rows:
            add('<p>'+s.get('level','')+' '+line(s)+'</p>')
        if not rows:
            add('<p>No verified commentary.</p>')
    add('<h2>1 Summary</h2>')
    group('summary')
    if not d['analysis']:
        for name in ('revenue','ocf','buybacks','equity','z'):
            m = next((x for x in reversed(d['metrics']) if x['name']==name),None)
            if m:
                add(f"<p>{refs([m['id']])} {m['value']:,.2f} {m['unit']}</p>")
    def gate(x):
        return x['sufficiency']+' '+', '.join(x['reasons'])
    add('<h2>Models</h2>')
    for x in d['models']:
        details = {k:v for k,v in x.items() if k not in ('name','formula','ids','sufficiency','reasons','status')}
        add('<h3>'+x['name']+'</h3><p>'+escape(gate(x))+'</p><p>'+escape(x['formula'])+'</p><p>'+
            escape(json.dumps(details))+'</p><small>'+escape(' '.join(x['ids']))+'</small>')
    add('<p>Peer comparison - '+escape(str(d['peers']))+'</p>')
    add('<h2>2 Event timeline</h2>')
    for e in d['events']:
        labels = ', '.join(k+' '+v for k,v in e['items'].items())
        add(f"""<p id="{e['id']}"><a href="{escape(e['url'])}">{e['filed']} 8-K</a> {labels}</p>""")
        for field in ('what','company_reason','quote'):
            if field in e:
                add('<p>'+field+' - '+escape(e[field])+'</p>')
    add('<h2>3 Metrics</h2>First filed. USD unless marked ratio. Debt coverage follows the cited tag.')
    zs = [m for m in d['metrics'] if m['name']=='z']
    if zs:
        add(f"<h3>Z'' from {zs[0]['end']} to {zs[-1]['end']}</h3><svg viewBox='0 0 800 180'><path stroke='gray' d='M0 90H800'/>")
        scale = 80/max(1,max(abs(m['value']) for m in zs))
        for i,m in enumerate(zs):
            x,y = 20+760*i/max(1,len(zs)-1),90-scale*m['value']
            add(f"<path stroke='teal' stroke-width='12' d='M{x} 90V{y}'><title>{m['end']} {m['value']:.2f}</title></path>")
        add('</svg>')
    fs = {f['id']:f for f in d['facts']}
    add('<table><tr><th>Period / metric<th>Value<th>Filed / fact</tr>')
    for m in reversed(d['metrics']):
        add(f"""<tr id="{m['id']}"><td>{m['end']} {m['name']}<br><small>{escape(m['formula'])} / {escape(gate(m))}</small><td>{m['value']:,.2f} {m['unit']}<td>""")
        for key in m['ids']:
            f = fs[key]
            add(f"""<a href="{f['url']}">{f['filed']}</a> <small>{key}</small><br>""")
        add('</tr>')
    add('</table><h3>Signals</h3>')
    for s in reversed(d['signals']):
        add(f"""<p id="{s['id']}">{s['signal']} {escape(s['rule'])} - {s.get('zone',s['fired'])} / earlier years fired {s['earlier_years']} / {escape(gate(s))} {refs(s['ids'])}</p>""")
    add('<h2>4 Drivers</h2>')
    group('drivers')
    add('<h2>5 Good / bad / unclear</h2>')
    for k in ('good','bad','unclear'):
        add('<h3>'+k.title()+'</h3>')
        group(k)
    add('<h2>6 Scenarios</h2>')
    for scenario in d['analysis'].get('scenarios',[]):
        add('<section>'+''.join('<p>'+k+' - '+line(v)+'</p>' for k,v in scenario.items())+'</section>')
    add('<h2>7 Literature for and against</h2>')
    if not d['cards']:
        add('no literature found')
    for c in d['cards']:
        add('<p>'+escape(' | '.join(str(c.get(k,'')) for k in
            'signal stance title year url claim quote scope where_it_fails status limit'.split()))+'</p>')
    add(f"<h2>8 What the agent does not know</h2>Rejected count: {len(d['rejected'])}. "
        f"Later value changes in JSON: {len(d['restatements'])}. Events without verified excerpts: "
        f"{sum('quote' not in e for e in d['events'])}. Operating income approximates EBIT.")
    group('unknowns')
    return '\n'.join(h)

class Plain(events.HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.skip = False
    def handle_starttag(self,tag,attrs):
        if tag in ('style','svg','title'):
            self.skip = True
        if tag in ('p','tr','h1','h2','h3','section'):
            self.lines.append('\n')
        if tag=='a' and dict(attrs)['href'].startswith('https:'):
            self.lines.append(dict(attrs)['href'])
    def handle_endtag(self,tag):
        if tag in ('style','svg','title'):
            self.skip = False
    def handle_data(self,data):
        if not self.skip and data.strip():
            self.lines.append(data.strip())

def save(d):
    path = sec.ROOT/'out'/f"dossier_{d['ticker']}_{d['cutoff']}"
    path.parent.mkdir(exist_ok=True)
    html = render(d)
    path.with_suffix('.html').write_text(html)
    plain = Plain()
    plain.feed(html)
    path.with_suffix('.md').write_text(' '.join(plain.lines).strip()+'\n')
    path.with_suffix('.json').write_text(json.dumps(d,indent=2))
    print(path.with_suffix('.html'))
