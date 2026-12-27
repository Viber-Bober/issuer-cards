import re, unicodedata
from datetime import datetime
from decimal import Decimal

advice = re.compile(r'\b(buy|sell|hold|(?:buying|selling) (?:the |this |your )?(?:stock|shares|position)|recommend\w*|target prices?|price targets?|stock price|share price|overweight|underweight|strong long|short the stock|invest in|accumulate|divest|go (long|short)|avoid (the )?(stock|shares)|should (exit|invest|purchase)|purchase shares)\b',re.I)
months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
month = '(?:'+'|'.join(months)+')[a-z]*'
dates = re.compile(r'\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|'+month+r' \d{1,2},? \d{4}|\d{1,2} '+month+r' \d{4}|'+month+r' \d{4})\b',re.I)
number = re.compile(r'([-+]?\d[\d,]*(?:\.\d+)?)\s*(billions?|millions?|bn|mm|m|b|%)?\b',re.I)

def reason(s,index,cutoff):
    if not isinstance(s,dict) or not isinstance(s.get('text'),str) or not s['text'].strip():
        return 'missing text'
    ids = s.get('ids')
    if not ids or not isinstance(ids,list) or any(not isinstance(i,str) or i not in index for i in ids):
        return 'missing or unknown citation'
    records = [index[i] for i in ids]
    text = unicodedata.normalize('NFKC',s['text']).replace('−','-')
    if advice.search(text) or re.search(r'(?i)\b(?:purchase|dump|short|exit|trim|add to|reduce) (?:your |the |this )?(?:position|stake|shares|stock)\b',text):
        return 'advice or price'
    if '"' in text or '“' in text or 'quote' in s:
        if len(records)!=1 or not isinstance(s.get('quote'),str) or not s['quote'].strip() or s['quote'] not in records[0].get('text',''):
            return 'unverified quote'
    for raw in dates.findall(text):
        normalized = re.sub(month,lambda m:m[0][:3],raw.replace(',',''),flags=re.I)
        for fmt in ('%Y-%m-%d','%Y/%m/%d','%m/%d/%Y','%b %d %Y','%d %b %Y','%b %Y'):
            try:
                day = datetime.strptime(normalized,fmt).date()
                break
            except ValueError:
                pass
        else:
            return 'invalid date'
        if day.isoformat()>cutoff:
            return 'future date'
    text = dates.sub('',text)
    text = re.sub(r'(-)\s*\$|\$\s*(-)', '-',text)
    text = re.sub(r'\b(?:8-K|10-[KQ]|Z\x27\x27)\b','',text,flags=re.I)
    for r in records:
        for code in r.get('items',{}):
            text = re.sub(r'\b(?:item\s+)?'+re.escape(code)+r'\b','',text,flags=re.I)
    unit = 6 if re.search(r'(?i)\bmillions?\b',text) else 9 if re.search(r'(?i)\bbillions?\b',text) else 0
    for raw,suffix in number.findall(text):
        if re.fullmatch('(19|20)[0-9]{2}',raw) and not suffix and '$'+raw not in text:
            if raw>cutoff[:4]:
                return 'future year'
            continue
        scale = {'million':6,'millions':6,'mm':6,'m':6,'billion':9,'billions':9,'bn':9,'b':9}.get(suffix.lower(),0)
        if 'quote' in s and re.search(r'(?<![\d.,])'+re.escape(raw)+r'(?![\d]|[.,]\d)', s['quote']):
            continue  # the company's own number, inside a quote already verified word for word
        n = Decimal(raw.replace(',',''))
        if suffix=='%' or not any('value' in r and (not k or r['unit']=='USD') and
              (Decimal(str(r['value']))/10**k).quantize(n)==n
              for r in records for k in ([scale] if scale else {0,unit})):
            return 'unsupported number'
    return ''
