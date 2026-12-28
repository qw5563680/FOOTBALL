"""英足总杯同一季里：赢了这一轮、下一轮没出现的编号（甲），和没踢过上一轮、以前也没在这一轮起头过、却在下一轮冒出来的编号（乙）。两边名字像的，多半是接口中途换了编号。
用法：python3 -I facup_next.py <venues.jsonl> <赛季,赛季>"""
import collections, json, sys, difflib
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; F = {'FT', 'AET', 'PEN', 'AWD', 'WO'}
ORD = ['Extra Preliminary Round', 'Preliminary Round', '1st Round Qualifying', '2nd Round Qualifying', '3rd Round Qualifying', '4th Round Qualifying', '1/128-finals', '1st Round', 'Round of 128', '2nd Round', 'Round of 64', '3rd Round']
def base(r): return r.replace(' Replays', '').replace(' Replay', '').strip()
for y in map(int, sys.argv[2].split(',')):
    G = [r for r in V if r[1] == 45 and r[2] == y]; rounds = [o for o in ORD if any(base(r[3]) == o for r in G)]
    first = {}; name = {}; win = collections.defaultdict(set); play = collections.defaultdict(set)
    for r in sorted(G, key=lambda r: r[4]):
        o = base(r[3])
        if o not in rounds: continue
        k = rounds.index(o)
        for i, n in ((r[5], r[6]), (r[7], r[8])): play[k].add(i); first.setdefault(i, k); name[i] = n
    for k in range(len(rounds) - 1):
        nxt = play[k + 1]; loser = set(); tie = collections.defaultdict(list)
        for r in G:
            if base(r[3]) == rounds[k] and r[12 - 0] is not None: tie[frozenset((r[5], r[7]))].append(r)
        gone = []
        for pair, rs in tie.items():
            if len(pair) == 2 and not (pair & nxt) and nxt: gone.append(sorted(pair))
        fresh = [i for i in nxt if first[i] == k + 1]
        for a, b in gone:
            c = [(difflib.SequenceMatcher(None, name[x].lower(), name[i].lower()).ratio(), x, i) for x in (a, b) for i in fresh]
            c = [t for t in sorted(c, reverse=True)[:1] if t[0] > .55]
            print(y, rounds[k], '两边下一轮都没出现：', a, name[a], '/', b, name[b], '｜下一轮像的新编号：', '、'.join('%s %s（%.2f）' % (i, name[i], s) for s, x, i in c))
