import json,sys
ids=set(map(int,sys.argv[1:])) if len(sys.argv)>1 else None
inf=json.load(open('infect.json'))
for l in open('core.jsonl'):
    m=json.loads(l)
    if (ids and m['id'] in ids) or (ids is None and not inf.get(str(m['id']))):
        o,n=m['old'],m['new']
        print(f"{m['id']} {m['file'].split('/')[-1]}:{m['line']} {m['func']} [{m['kind']}]\n   - {' '.join(o.split())[:210]}\n   + {' '.join(n.split())[:210]}")
