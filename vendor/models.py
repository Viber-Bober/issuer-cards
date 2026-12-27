import json, math, statistics as stats
from datetime import date
import sec

# Approximate CPI-U annual averages. Use the completed calendar year before fiscal end.
CPI = dict(enumerate([215.303,214.537,218.056,224.939,229.594,232.957,236.736,237.017,
                      240.007,245.120,251.107,255.657,258.811,270.970,292.655,304.700,313.689],2008))
CPI[1968] = 34.8
day = date.fromisoformat

def annual(ms):
    rows = {}
    for m in ms:
        rows.setdefault(m['end'],{})[m['name']] = m
    ends = sorted(e for e,r in rows.items() if r.keys() & sec.CONFIG['flows'].keys())
    end = ends[-1] if ends else None
    data, result = {}, []
    for i,e in enumerate(reversed(ends[-3:])):
        if i and not 350 <= (day(ends[-i])-day(e)).days <= 380:
            break
        data.update({k+'_'*i:v for k,v in rows[e].items()})
    def run(name,keys,formula,fn,**extra):
        keys = keys.split()
        ids = list(dict.fromkeys(j for k in keys if k in data for j in data[k]['ids']))
        item = dict(name=name,end=end,ids=ids,formula=formula,**extra)
        result.append(item)
        if 'liabilities' in keys and data.get('liabilities',{}).get('calculated'):
            item['calculated'] = True
        missing = [k for k in keys if k not in data]
        if missing:
            item['status'] = 'not computed: missing '+', '.join(missing)
            return
        try:
            item.update(fn(*(data[k]['value'] for k in keys)))
        except (ValueError,ZeroDivisionError):
            item['status'] = 'not computed: invalid denominator or log'
    def o(a,l,ca,cl,n,c,b):
        year = int(end[:4])-1
        if year not in CPI:
            return dict(status='not computed: missing CPI-U '+str(year))
        index = 100*CPI[year]/CPI[1968]  # Ohlson price index has base 1968 = 100
        score = (-1.32-.407*math.log(a/index)+6.03*l/a-1.43*(ca-cl)/a+.0757*cl/ca
                 -1.72*(l>a)-2.37*n/a-1.83*c/l+.285*(n<0 and b<0)-.521*(n-b)/(abs(n)+abs(b)))
        return dict(value=score,p=(1+math.tanh(score/2))/2,cpi_year=year,cpi_index=index)
    base = 'assets liabilities current_assets current_liabilities net_income'
    run('Ohlson O',base+' ocf net_income_',
        '-1.32-.407 ln(TA USD/CPI)+6.03 TL/TA-1.43 WC/TA+.0757 CL/CA-1.72[TL>TA]-2.37 NI/TA-1.83 CFO/TL+.285[two losses]-.521 dNI/(|NI|+|NIprev|). CPI-U with 1968=100 as stand-in for the GNP index (approximation). p=logistic(O)',o,label='rank only, not calibrated')
    def x(a,l,ca,cl,n):
        score = -4.336-4.513*n/a+5.679*l/a+.004*ca/cl
        return dict(value=score,p=stats.NormalDist().cdf(score))
    run('Zmijewski X',base,'-4.336-4.513 NI/TA+5.679 TL/TA+.004 CA/CL, p=normal CDF(X)',x,label='not calibrated')
    def beneish(n,c,*args):
        def ratios(ar,s,g,ca,p,a,d,h,l,b):
            return ar/s,g/s,1-(ca+p)/a,s,d/(d+p),h/s,(l+b)/a
        now,old = ratios(*args[:10]),ratios(*args[10:])
        indices = [y/z if i not in (1,4) else z/y for i,(y,z) in enumerate(zip(now,old))]
        indices.insert(6,(n-c)/args[5])
        score = -4.84+sum(w*v for w,v in zip([.92,.528,.404,.892,.115,-.172,4.679,-.327],indices))
        return dict(value=score,flag=score>-1.78,components=dict(zip('DSRI GMI AQI SGI DEPI SGAI TATA LVGI'.split(),indices)))
    keys = 'ar revenue gross current_assets ppe assets dep sga current_liabilities ltd'
    run('Beneish M','net_income ocf '+keys+' '+' '.join(k+'_' for k in keys.split()),
        '-4.84+.92 DSRI+.528 GMI+.404 AQI+.892 SGI+.115 DEPI-.172 SGAI+4.679 TATA-.327 LVGI. TATA=(NI-CFO)/TA',
        beneish,label='Accounting quality flag > -1.78 only. Card receivables and D&A may proxy AR and depreciation.')
    def pi(n,c,a,b,p,q,l,h,u,v,i,j,s,t,g,r,shares,previous):
        note = ''
        if shares/previous > 500 or previous/shares > 500:  # filer reported one year in thousands
            shares, previous = (shares*1000, previous) if previous > shares else (shares, previous*1000)
            note = 'share count unit error in the filing corrected x1000'
        bits = [n/b>0,c>0,n/b>p/q,c>n,l/((a+b)/2)<h/((b+q)/2),u/v>i/j,
                shares<=previous,g/s>r/t,s/b>t/q]
        return dict(value=sum(bits),note=note,components=dict(zip('ROA CFO delta_ROA accrual leverage liquidity no_dilution margin turnover'.split(),bits)))
    run('Piotroski F','net_income ocf assets assets_ net_income_ assets__ ltd ltd_ current_assets current_liabilities current_assets_ current_liabilities_ revenue revenue_ gross gross_ shares shares_',
        'Count positive ROA, positive CFO, rising ROA, CFO>NI, falling LTD/avg TA, rising CA/CL, shares flat or down (proxy), rising gross margin and turnover. Beginning TA for ROA and turnover.',
        pi)
    def dupont(n,s,a,b,e,f):
        if min(e,(e+f)/2)<=0:
            return dict(status='not computed: nonpositive equity')
        factors = [n/s,2*s/(a+b),(a+b)/(e+f)]
        return dict(value=math.prod(factors),factors=factors)
    run('DuPont','net_income revenue assets assets_ equity equity_','NI/sales * sales/avg TA * avg TA/avg equity',dupont)
    run('Accruals','net_income ocf assets assets_','(NI-CFO)/avg TA',lambda n,c,a,b:dict(value=2*(n-c)/(a+b)))
    run('Cash runway','cash ocf','cash/-CFO in years',lambda h,c:dict(value=h/-c) if c<0 else dict(status='not computed: no cash burn'))
    return result

def cusum(facts):
    flows = sec.CONFIG['flows']
    quarters,annuals = {},{}
    for f in facts:
        if not f['start']:
            continue
        length = (day(f['end'])-day(f['start'])).days
        dest = quarters if 75<=length<=105 else annuals if 350<=length<=380 else None
        if dest is None:
            continue
        for k in ('revenue','operating_income'):
            if f['tag'] in flows[k]:
                r = dest.setdefault(f['end'],{})
                if k not in r or (f['filed'],flows[k].index(f['tag']))<r[k]['rank']:
                    r[k] = dict(value=f['value'],ids=[f['id']],rank=(f['filed'],flows[k].index(f['tag'])),start=f['start'])
    for e,r in annuals.items():
        for k,f in r.items():
            prior = [q[k] for d,q in quarters.items() if f['start']<=d<e and k in q]
            if len(prior)==3:
                quarters.setdefault(e,{}).setdefault(k,dict(value=f['value']-sum(x['value'] for x in prior),
                    ids=f['ids']+[i for x in prior for i in x['ids']]))
    filed = {f["id"]:f["filed"] for f in facts}
    margins,changes,ids = {},[],[]
    for e,r in sorted(quarters.items()):
        if len(r)!=2 or not r['revenue']['value']:
            continue
        margin = r['operating_income']['value']/r['revenue']['value']
        keys = [i for x in r.values() for i in x['ids']]
        for d,(prev,refs) in margins.items():
            if 350<=(day(e)-day(d)).days<=380:
                changes.append((e,margin-prev,max(filed[i] for i in keys+refs)))
                ids.extend(keys+refs)
                break
        margins[e] = margin,keys
    item = dict(name='CUSUM',ids=list(dict.fromkeys(ids)),end=max(margins,default=None),first_alarm=None,
        formula='z = standardized YoY change in quarterly operating margin, first 20 changes as baseline. S=max(0,S-z-0.5). Alarm S>4 (quarter end)')
    baseline = [v for _,v,_ in changes[:20]]
    if len(changes)<=20 or not stats.stdev(baseline):
        return dict(item,status='not computed: missing variable 20-quarter baseline or subsequent observation')
    mu,sd,total = stats.mean(baseline),stats.stdev(baseline),0
    available = max(d for _,_,d in changes[:20])
    for e,v,d in changes[20:]:
        available = max(available,d)
        total = max(0,total-(v-mu)/sd-.5)
        if total>4 and not item['first_alarm']:
            item.update(first_alarm=e,observable_from=available)
    return dict(item,value=total,baseline_mean=mu,baseline_sd=sd,observations=len(changes))

def gates(ms,models,signals,facts,cutoff,bank):
    annual = max((f['filed'] for f in facts if f['form']=='10-K' and f['start']
                  and 350<=(day(f['end'])-day(f['start'])).days<=380),default=None)
    issues = []
    if not annual:
        issues.append('missing annual report')
    else:
        a,b = day(annual),day(cutoff)
        months = (b.year-a.year)*12+b.month-a.month
        if months>15 or months==15 and b.day>a.day:
            issues.append('stale annual report')
    gaps = {m['end']:m['value'] for m in ms if m['name']=='balance_gap'}
    by_id = {f['id']:f for f in facts}
    metric_ids = {m['id']:m['ids'] for m in ms}
    for x in ms+models+signals:
        reasons = issues.copy()
        if x.get('calculated'):
            reasons.append('calculated liabilities')
        refs = [by_id[i] for key in x['ids'] for i in metric_ids.get(key,[key])]
        if gaps.get(x['end']) or any(gaps.get(f['end']) for f in refs):
            reasons.append('balance mismatch')
        if x['end'] and x['end'] not in gaps and x.get('name')!='CUSUM':
            reasons.append('missing balance check')
        if any(f['tag'] in ('CreditAndDebitCardReceivablesAtCarryingValue','NetIncomeLossAvailableToCommonStockholdersBasic') for f in refs):
            reasons.append('proxy input')
        if 'signal' in x:
            reasons.append('signal not validated')
        if x.get('name') in ('Beneish M','Piotroski F','Ohlson O'):
            reasons.append('approximation')
        if bank:
            reasons.append('financial firm')
        missing = 'status' in x or not x['ids']
        x.update(sufficiency='no' if missing or bank and ('signal' in x or 'unit' not in x or x.get('name')=='z') else 'limited' if reasons else 'sufficient',
                 reasons=reasons+([x.get('status') or x.get('rule')] if missing else []))

def peers(ms):
    asset = next((m for m in reversed(ms) if m['name']=='assets'),None)
    paths = sorted((sec.ROOT/'data/cache').glob('*frames*Assets_USD_*.json'))
    if not paths or not asset:
        return 'not computed'
    vals = [r['val'] for r in json.loads(paths[-1].read_text())['data'] if r['val']>1e8]
    if not vals:
        return 'not computed'
    med = stats.median(vals)
    mad = stats.median(abs(v-med) for v in vals)
    v = asset['value']
    return dict(metric=asset['id'],frame=paths[-1].name,sufficiency='limited',label='latest values, no industry filter, assets >100M',
                percentile=100*sum(x<=v for x in vals)/len(vals),robust_z=.67449*(v-med)/mad if mad else 'not computed')
