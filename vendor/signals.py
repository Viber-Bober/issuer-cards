import json
from sec import ROOT

def compute(metrics,cards):
    limits = json.loads((ROOT/'signals.json').read_text())
    rows, result = {}, []
    for m in metrics:
        rows.setdefault(m['end'],{})[m['name']] = m
    for key in ('ocf','buybacks','equity','z'):
        history = []
        for end,r in sorted(rows.items()):
            if key not in r or key=='buybacks' and 'ocf' not in r:
                continue
            m = r[key]
            v = m['value']
            s = dict(id='S_'+key+'_'+end,signal=key,end=end,value=v,unit=m['unit'],ids=[m['id']])
            if m.get('calculated'):
                s['calculated'] = True
            if key=='z':
                lo,hi = limits['distress'],limits['safe']
                zone = 'distress' if v<lo else 'safe' if v>hi else 'grey'
                s.update(zone=zone,rule=f"Z'' distress < {lo}, safe > {hi}, otherwise grey",fired=zone=='distress')
            elif key=='buybacks':
                s['ids'].append(r['ocf']['id'])
                s.update(rule=f"buybacks > max(ocf,{limits[key]})",fired=v>max(limits[key],r['ocf']['value']))
            else:
                s.update(rule=f'{key} < {limits[key]}',fired=v<limits[key])
            history.append(s)
        if history:
            s = history[-1]
            s['earlier_years'] = len({x['end'][:4] for x in history[:-1] if x['fired'] and x['end'][:4]<s['end'][:4]})
            names = ('safe','distress','z') if key=='z' else (key,)
            s['cards'] = {a:[c['id'] for c in cards if c['signal'] in names and c['stance']==a] for a in ('for','against')}
            result.append(s)
        else:
            result.append(dict(id='S_'+key,signal=key,end=None,rule='not computed: missing '+key+('/ocf' if key=='buybacks' else ''),ids=[],fired=None,earlier_years=0))
    return result
