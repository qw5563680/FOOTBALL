"""从维基原文里挑出带某个词的比赛框和表格行：python3 -I wbox.py <页> <正则> [只看哪几种：box,row,line]"""
import re, sys
t = open(sys.argv[1], encoding='utf-8').read(); pat = re.compile(sys.argv[2]); kinds = (sys.argv[3] if len(sys.argv) > 3 else 'box,row').split(',')
def clean(s):
    s = re.sub(r'<ref[^>]*/>|<ref.*?</ref>', '', s, flags=re.S); s = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', s); s = re.sub(r"'''?|<br ?/?>", ' ', s)
    s = re.sub(r'\{\{(?:flag\w*|fb\w*|Flag\w*|Fb\w*)\|([^{}|]*)[^{}]*\}\}', r'(\1)', s); return re.sub(r'\s+', ' ', s).strip()
def tpl(name):
    for m in re.finditer(r'\{\{\s*(?:' + name + ')', t):
        i, dep, j = m.start(), 0, m.start()
        while j < len(t):
            if t[j:j + 2] == '{{': dep += 1; j += 2; continue
            if t[j:j + 2] == '}}':
                dep -= 1; j += 2
                if not dep: break
                continue
            j += 1
        yield i, t[i:j]
def head(i):
    h = [m for m in re.finditer(r'(?m)^(=+)\s*(.*?)\s*\1\s*$', t[:i])]; return ' / '.join(clean(m[2]) for m in h[-2:])
if 'box' in kinds:
    for i, b in tpl('[Ff]ootball ?box|[Ff]ootballbox collapsible|[Tt]wolegged|[Oo]ne[Ll]eg[Rr]esult|OneLegResult'):
        if pat.search(b):
            f = dict(re.findall(r'\|\s*(date|time|team1|team2|score|penaltyscore|aggregatescore|report|aet)\s*=\s*([^\n]*)', b)); print('框', t[:i].count('\n') + 1, '|', head(i), '|', {k: clean(v)[:110] for k, v in f.items() if v.strip()} or clean(b)[:260])
if 'row' in kinds:
    for m in re.finditer(r'(?ms)^\|-(.*?)(?=^\|-|^\|\})', t):
        if pat.search(m[1]) and len(m[1]) < 2500: print('行', t[:m.start()].count('\n') + 1, '|', head(m.start()), '|', clean(m[1])[:300])
if 'line' in kinds:
    for n, l in enumerate(t.split('\n'), 1):
        if pat.search(l): print('字', n, clean(l)[:420])
