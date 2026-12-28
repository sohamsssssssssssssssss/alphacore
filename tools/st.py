import json,sys,collections
S='/tmp/claude-0/s/945936323661/scratchpad/mut/'
r=[json.loads(l) for l in open(S+(sys.argv[1] if len(sys.argv)>1 else 'round1.out'))]
print(len(r),dict(collections.Counter(x['verdict'] for x in r)),'maxid',max(x['id'] for x in r))
done={int(l.split()[0]) for f in ("k1.log","j1.log","j2.log","j3.log","j4.log","j5.log","j6.log","j7.log") if __import__("os").path.exists(S+f) for l in open(S+f) if "caught by" in l}
EQ={1041,1312,1323,1324,1357,1359,1358,1361,1385,1400,1581,1582,1589,1603,1627,1641,1718,1737,1758,1764,38,45,162,201,296,324,497,444,450,451,404,405,409,413,607,690,791,435,816,879}
print('need work', sorted(x['id'] for x in r if x['verdict']!='caught' and x['id'] not in done|EQ))
