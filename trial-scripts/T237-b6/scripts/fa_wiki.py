"""英足总杯资格赛：接口存档的每一场和公开赛季页的对阵表逐场对（同一季、比分一样、两边名字最像的那一行），列出「编号名和页上写的不是同一个名字」的。只读。
用法：python3 -I fa_wiki.py <venues.jsonl> <wiki 文件夹> <季，逗号隔开> [详细=1]"""
import collections, difflib, glob, json, re, sys, unicodedata, urllib.parse
ys = [int(y) for y in sys.argv[3].split(',')]; det = len(sys.argv) > 4
V = [r for r in (json.loads(l) for l in open(sys.argv[1], encoding='utf-8')) if r[1] == 45]
GEN = {'fc', 'afc', 'f', 'c', 'the', 'and', 'football', 'club', 'a'}
SYN = {'utd': 'united', 'ath': 'athletic', 'st.': 'st', 'nth': 'north', 'n': 'north', 'res': 'reserves', 'wdrs': 'wanderers', 'w': 'wanderers'}
def toks(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('&', ' and ').replace("'", '').replace('-', ' ')
    return [SYN.get(w, w) for w in re.sub(r'[^a-z0-9 ]', ' ', s).split() if w not in GEN]
def clean(c):
    c = re.sub(r'<ref.*?(</ref>|/>)', '', c, flags=re.S); c = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', c); c = re.sub(r"\{\{[^{}]*\}\}|'''?|<[^>]+>", ' ', c); return re.sub(r'\s+', ' ', re.sub(r'\(\d+\)', ' ', c)).strip(' |')
def link(c):
    m = re.search(r'\[\[([^|\]]*)', c); return re.sub(r'\s*[AF]\.?F?\.?C\.?$', '', m[1]).strip() if m else ''
W = {}
for y in ys:
    f = [p for p in glob.glob(sys.argv[2] + '/en_*FA_Cup_qualifying_rounds.txt') if urllib.parse.unquote(p.split('/')[-1]).startswith('en_%d–%02d' % (y, (y + 1) % 100))]
    if not f: continue
    rows = []; t = open(f[0], encoding='utf-8').read()
    for n, line in enumerate(t.split('\n'), 1):
        c = [x.strip() for x in line.split('||')]
        if len(c) < 4: continue
        for i in range(1, len(c) - 1):
            s = clean(c[i]); m = re.match(r'^(\d+)\s*[–—-]\s*(\d+)', s) or re.match(r"^(\d+)\s*[–—-]\s*(\d+)", re.sub(r"[^0-9–—-]", '', s))
            if m: rows.append((clean(c[i - 1]), int(m[1]), int(m[2]), clean(c[i + 1]), n, link(c[i - 1]), link(c[i + 1]))); break
    W[y] = rows
sim = lambda a, b: difflib.SequenceMatcher(None, ' '.join(a), ' '.join(b)).ratio()
G = collections.defaultdict(list); no = []; ok = 0; tot = 0
for r in V:
    if r[2] not in W or r[12] is None or 'qualif' not in r[3].lower() and 'prelim' not in r[3].lower(): continue
    tot += 1; h, a = toks(r[6]), toks(r[8]); best = None
    for x in W[r[2]]:
        if (x[1], x[2]) != (r[12], r[13]): continue
        s = max(sim(h, toks(x[0])), sim(h, toks(x[5]))) + max(sim(a, toks(x[3])), sim(a, toks(x[6])))
        if best is None or s > best[0]: best = (s, x)
    if best is None or best[0] < 1.2: no.append((r, best)); continue
    x = best[1]; ok += 1
    for i, nm, mine, w, l in ((r[5], r[6], h, x[0], x[5]), (r[7], r[8], a, x[3], x[6])):
        if set(mine) not in (set(toks(w)), set(toks(l))): G[i, nm, w if not l else l].append((r[2], r[0], x[4]))
print('页', {y: len(v) for y, v in W.items()}, '要对的场', tot, '对上', ok, '没对上', len(no), '名字不一样的组', len(G))
if det:
    for (i, nm, w), v in sorted(G.items()): print(i, nm, '｜页上', w, '｜', len(v), sorted({z[0] for z in v}), [z[1] for z in v][:8])
    print('== 没对上')
    for r, b in no: print(r[0], r[4][:10], r[3][:28], r[5], r[6], r[12], r[13], r[7], r[8], '｜最像', (round(b[0], 2), b[1][0], b[1][3], b[1][4]) if b else None)
