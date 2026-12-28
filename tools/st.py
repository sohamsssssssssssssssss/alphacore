import json,sys,collections
S='/tmp/claude-0/s/945936323661/scratchpad/mut/'
r=[json.loads(l) for l in open(S+(sys.argv[1] if len(sys.argv)>1 else 'round1.out'))]
print(len(r),collections.Counter(x['verdict'] for x in r),'secs/4',round(sum(x.get('secs') or 0 for x in r)/4), 'maxid',max(x['id'] for x in r))
print('survived', [x['id'] for x in r if x['verdict']=='survived'])
print('odd', [(x['id'],x['verdict'],x.get('by')) for x in r if x['verdict'] not in('caught','survived','no test reaches it')][:10])
