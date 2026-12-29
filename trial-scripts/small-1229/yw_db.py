import json, sys, re, collections
teams = {}
for line in open(sys.argv[1]):
    r = json.loads(line)
    teams[r[0]] = r[1]
pat = re.compile(r'女|U\d\d|青年|少年|奥运|亚运')
c = collections.defaultdict(list)
n = 0; first = last = None
for line in sys.stdin:
    r = json.loads(line)
    if r[1] != 'jc':
        continue
    n += 1
    first = min(first or r[5], r[5]); last = max(last or r[5], r[5])
    h, a = teams.get(r[3], '?'), teams.get(r[4], '?')
    if pat.search(r[2] + h + a):
        c[r[2]].append((r[5][:10], h, a, r[7]))
print('jc 行', n, first, last)
for k, v in sorted(c.items(), key=lambda x: -len(x[1])):
    v.sort()
    print(len(v), k, v[0], v[-1])
