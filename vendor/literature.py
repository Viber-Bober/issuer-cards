import json, sys, re
from urllib.parse import urlencode
from xml.etree import ElementTree as ET
import sec

def query(params):
    xml = sec.get('https://export.arxiv.org/api/query?'+urlencode(params))
    for entry in ET.fromstring(xml).findall('{*}entry'):
        print(*(entry.findtext('{*}'+k) for k in ('id','title','summary')),sep='\n')

def cards(cutoff):
    sources, later = {}, {}
    for path in (sec.ROOT/'data/cache').glob('export.arxiv.org_api_query*'):
        for entry in ET.parse(path).findall('{*}entry'):
            url = entry.findtext('{*}id').replace('http:', 'https:')
            sources[url] = entry.findtext('{*}summary')
            later[url] = (entry.findtext('{*}updated') or '9999')[:10] > cutoff
    result = []
    for c in json.loads((sec.ROOT/'cards.json').read_text()):
        if not set('id title year url claim quote scope where_it_fails signal stance status'.split())<=c.keys():
            continue
        url = c['url'].replace('http:', 'https:')
        if url not in sources or c['stance'] not in ('for','against'):
            continue
        if c['status']=='abstract':
            source = sources[url]
            c['limit'] = 'cannot justify a threshold'
        elif c['status']=='full_text' and re.search(r'v\d+$',url):
            path = sec.cache(url.replace('/abs/','/html/'))
            source = path.read_text() if path.exists() else ''
        else:
            continue
        if c['quote'].strip() and c['quote'] in source:
            if later[url]:  # method literature only: never part of the model's company input
                c['limit'] = (c.get('limit','') + '; published after the dossier date, method context only').strip('; ')
            result.append(c)
    return result

if __name__=='__main__':
    mode,*args = sys.argv[1:]
    query({'search_query':'all:'+' '.join(args)} if mode=='search' else {'id_list':','.join(args)})
