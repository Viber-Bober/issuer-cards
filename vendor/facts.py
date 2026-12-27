from hashlib import sha256
from sec import CONFIG

def load(db, source, cutoff):
    db.execute('DROP TABLE IF EXISTS temp.facts')
    db.execute('CREATE TEMP TABLE facts(id PRIMARY KEY,tag,unit,start,end,value,filed,accn,form)')
    tags = {t for group in ('flows','balances') for ts in CONFIG[group].values() for t in ts}
    for tag in sorted(tags):
        unit = 'shares' if tag=='CommonStockSharesOutstanding' else 'USD'
        for x in source['facts']['us-gaap'].get(tag,{}).get('units',{}).get(unit,[]):
            if max(x['filed'],x['end']) > cutoff or x['form'].split('/')[0] not in ('10-K','10-Q'):
                continue
            row = (tag,unit,x.get('start'),x['end'],x['val'],x['filed'],x['accn'],x['form'])
            key = 'F'+sha256(repr(row).encode()).hexdigest()[:16]
            db.execute('INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?,?,?)',(key,*row))
    for s in CONFIG.get('supplements',[]):
        # Values read from a filing page where companyfacts has none. Same date filter as XBRL.
        if s['cik']==source.get('cik') and max(s['filed'],s['end'])<=cutoff:
            row = (s['tag'],'USD',None,s['end'],s['value'],s['filed'],s['accn'],s['form'])
            key = 'F'+sha256(repr(row).encode()).hexdigest()[:16]
            db.execute('INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?,?,?)',(key,*row))
    first, changes, previous = {}, [], {}
    for row in db.execute('SELECT * FROM facts ORDER BY filed,accn,id'):
        f = dict(row)
        k = f['tag'],f['start'],f['end']
        base = first.setdefault(k,f)
        prior = previous.get(k,base)
        if f['filed'] > prior['filed'] and f['value'] != prior['value']:
            changes.append(dict(f,original=base['id']))
        previous[k] = f
    return list(first.values()), changes
