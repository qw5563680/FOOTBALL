"""美职那 33 对「两家差一天」：拿公开的球队赛季页逐场对日子。只读。
用法：python3 -I mls_dates.py <pairs.json> <venues.jsonl> <页文件夹，逗号隔开> <out.json>"""
import datetime as dt, glob, json, os, re, sys, urllib.parse
P = [p for p in json.load(open(sys.argv[1], encoding='utf-8')) if p['league'] == '美职']
V = {}
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if r[1] == 253: V['apif:%d' % r[0]] = r
def boxes(t):
    for m in re.finditer(r'\{\{\s*[Ff]ootball ?box', t):
        i, d = m.start(), 0
        while i < len(t):
            if t[i:i + 2] == '{{': d += 1; i += 2; continue
            if t[i:i + 2] == '}}':
                d -= 1; i += 2
                if d == 0: break
                continue
            i += 1
        yield m.start(), t[m.start():i]
def field(b, *names):
    for n in names:
        m = re.search(r'\|\s*' + n + r'\s*=\s*(.*?)(?=\n?\s*\|\s*[a-z]+\d?\s*=|\}\}$)', b, re.S)
        if m: return m.group(1).strip()
    return ''
def clean(s):
    s = re.sub(r'<ref.*?(</ref>|/>)', '', s, flags=re.S); s = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', s); s = re.sub(r"\{\{[^{}]*\}\}|'''?|<[^>]+>", ' ', s)
    return re.sub(r'\s+', ' ', s).strip()
MON = {m: i + 1 for i, m in enumerate('January February March April May June July August September October November December'.split())}
def day(raw, year):
    raw0 = raw; m = re.search(r'\{\{\s*[Ss]tart date\s*\|\s*(\d{4})\s*\|\s*(\d+)\s*\|\s*(\d+)', raw)
    if m: return dt.date(int(m[1]), int(m[2]), int(m[3]))
    s = clean(raw0)
    m = re.search(r'(%s)\w*\.? (\d{1,2})(?:,? (\d{4}))?' % '|'.join(list(MON) + [x[:3] for x in MON]), s)
    if m:
        k = next(v for n, v in MON.items() if n.startswith(m[1][:3])); return dt.date(int(m[3] or year), k, int(m[2]))
    m = re.search(r'(\d{4})-(\d\d)-(\d\d)', s); return dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None
KEY = {'Inter Miami': 'Miami', 'Los Angeles FC': 'Los Angeles FC', 'Los Angeles Galaxy': 'Galaxy', 'New York City FC': 'New York City', 'New York Red Bulls': 'Red Bulls', 'St. Louis City': 'St. Louis', 'FC Cincinnati': 'Cincinnati', 'CF Montreal': 'Montr', 'Montreal Impact': 'Montr', 'DC United': 'D.C.', 'Seattle Sounders': 'Seattle', 'Vancouver Whitecaps': 'Vancouver', 'Minnesota United FC': 'Minnesota', 'Orlando City SC': 'Orlando', 'Nashville SC': 'Nashville', 'Columbus Crew': 'Columbus', 'Houston Dynamo': 'Houston', 'Sporting Kansas City': 'Kansas', 'San Jose Earthquakes': 'San Jose', 'New England Revolution': 'New England', 'Philadelphia Union': 'Philadelphia', 'Portland Timbers': 'Portland', 'Colorado Rapids': 'Colorado', 'Chicago Fire': 'Chicago', 'Atlanta United FC': 'Atlanta', 'Real Salt Lake': 'Salt Lake', 'FC Dallas': 'Dallas', 'Austin': 'Austin', 'Charlotte': 'Charlotte', 'Toronto FC': 'Toronto'}
def key(n): return KEY.get(n) or KEY.get(n.replace(' FC', '')) or n
pages = []
for d in sys.argv[3].split(','):
    for f in sorted(glob.glob(d + '/en_*season.txt')):
        t = open(f, encoding='utf-8').read(); y = int(re.search(r'en_(\d{4})', os.path.basename(f))[1]); club = urllib.parse.unquote(os.path.basename(f)[8:-11]).replace('_', ' ')
        pages.append((f, y, club, t))
out = []
for p in P:
    v = V.get(p['paid'])
    if not v: print('没有原件', p['paid']); continue
    h, a = v[6], v[8]; found = []
    for f, y, club, t in pages:
        if y != v[2]: continue
        for pos, b in boxes(t):
            t1, t2 = clean(field(b, 'team1', 'home')), clean(field(b, 'team2', 'away'))
            opp = clean(field(b, 'opponent'))
            if key(h).lower() in t1.lower() and key(a).lower() in t2.lower():
                if key(h) == 'Los Angeles FC' and 'galaxy' in t1.lower(): continue
                dd = day(field(b, 'date'), y); found.append((os.path.basename(f), t[:pos].count('\n') + 1, str(dd), clean(field(b, 'score'))))
    api = p['paid_utc'][:16]; fd = p['other_utc'][:16]
    out.append(dict(match_id=p['paid'], home=h, away=a, api_utc=api, fd_utc=fd, score=p['paid_score'], pages=found))
    print(p['paid'], h, '–', a, '接口', api, 'fd', fd, p['paid_score'], '|', found[:4])
json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('有页的', sum(bool(o['pages']) for o in out), '共', len(out))
