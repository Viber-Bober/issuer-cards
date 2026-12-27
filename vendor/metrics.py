from datetime import date
from sec import CONFIG

def compute(facts):
    flows, balances = CONFIG['flows'], CONFIG['balances']
    periods = {}
    for f in facts:
        end, start = f['end'], f['start']
        if start and (f['form'] != '10-K' or not 350 <= (date.fromisoformat(end)-date.fromisoformat(start)).days <= 380):
            continue
        for name,tags in (flows if start else balances).items():
            if f['tag'] in tags:
                row = periods.setdefault(end,{})
                rank = lambda x: (x['filed'],tags.index(x['tag']))
                if name not in row or rank(f) < rank(row[name]):
                    row[name] = f
    latest = max((d for d,r in periods.items() if 'assets' in r),default=None)
    result = []
    for end,r in sorted(periods.items()):
        if end != latest and not flows.keys() & r.keys():
            continue
        def add(name,value,formula,keys,unit='USD'):
            result.append(dict(id=name+'_'+end,name=name,end=end,value=value,formula=formula,
                               unit=unit,ids=[r[k]['id'] for k in keys]))
        for name,f in r.items():
            if name!='debt' or f['tag']!='LongTermDebtNoncurrent' or 'current_debt' not in r:
                add(name,f['value'],f['tag'],[name],f['unit'])
        if 'debt' in r and r['debt']['tag']=='LongTermDebtNoncurrent' and 'current_debt' in r:
            add('debt',r['debt']['value']+r['current_debt']['value'],'noncurrent + current debt',['debt','current_debt'])
        parts = ['total_equity'] if 'total_equity' in r else ['equity'] + (['minority'] if 'minority' in r else [])
        calculated = 'liabilities' not in r and 'assets' in r and ('total_equity' in r or 'equity' in r)
        if calculated:  # no Liabilities tag: assets minus all equity, minority interest included
            value = r['assets']['value']-sum(r[k]['value'] for k in parts)
            add('liabilities',value,'calculated: Assets - total equity incl. noncontrolling interest',['assets',*parts])
            result[-1]['calculated'] = True
            r = dict(r,liabilities=dict(r['assets'],value=value))
        elif 'assets' in r and 'liabilities' in r and parts[0] in r:
            gap = r['assets']['value'] - r['liabilities']['value'] - sum(r[k]['value'] for k in parts)
            add('balance_gap', gap, 'Assets - liabilities - total equity (expect 0)', ['assets','liabilities',*parts])
        keys = 'assets liabilities equity current_assets current_liabilities retained operating_income'.split()
        if all(k in r for k in keys[:3]):
            a,l,e = [r[k]['value'] for k in keys[:3]]
            if a and l and all(k in r for k in keys):
                ca,cl,re,op = [r[k]['value'] for k in keys[3:]]
                add('z',6.56*(ca-cl)/a+3.26*re/a+6.72*op/a+1.05*e/l,
                    "Z'' = 6.56*(CA-CL)/TA + 3.26*RE/TA + 6.72*operating_income/TA + 1.05*equity/liabilities",keys,'ratio')
                if calculated:
                    result[-1].update(calculated=True,ids=result[-1]['ids']+[r[k]['id'] for k in parts if k!='equity'])
    return result
