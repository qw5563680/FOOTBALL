"""存下来的公开网页：网址、取到的时间（文件时间）、SHA-256。供两个草稿脚本用。"""
import datetime as dt, hashlib, os, urllib.parse
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = {
    'dn_repesca.html': 'https://www.dn.pt/desportos/interior/futebol-conheca-o-sorteio-da-2-eliminatoria-da-taca-de-portugal-9831380.html',
    'dn1617.html': 'https://www.dn.pt/arquivo/diario-de-noticias/taca-de-portugal-resultados-da-edicao-201617-8508653.html',
    'jl5917.html': 'https://www.jleague.jp/news/article/5917/',
    'jl6781.html': 'https://www.jleague.jp/sp/news/article/6781/',
    'sk485929.html': 'https://www.soccer-king.jp/news/japan/emperorcup/20160828/485929.html',
    'mls_tor_leon.html': 'https://www.mlssoccer.com/news/recap-toronto-fc-2-club-leon-1',
    'fa_olyroos_g2.html': 'https://footballaustralia.com.au/news/match-preview-commbank-olyroos-v-korea-republic-u23-international-friendly-game-two',
    'isp_0911.html': 'https://isplus.com/article/view/isp202609110029',
    'topstar_16279297.html': 'https://www.topstarnews.net/news/articleView.html?idxno=16279297',
    'vnp_1148335.html': 'https://www.vietnamplus.vn/u23-viet-nam-dang-quang-giai-bong-da-quoc-te-u23-gia-lai-vtv-cup-2026-post1148335.vnp',
}


def source(name, says, line=None):
    """name：pages/ 里的文件名，或者维基英文版的条目名（空格写下划线）。line：存下来那份原文里的行号。"""
    if name in PAGES:
        path, url = os.path.join(HERE, 'pages', name), PAGES[name]
    else:
        path = os.path.join(HERE, 'wiki', 'en_' + urllib.parse.quote(name, safe="'().,!*") + '.txt')
        if not os.path.exists(path): path = os.path.join(HERE, 'wiki', 'en_' + name + '.txt')
        url = 'https://en.wikipedia.org/wiki/' + name
    data = open(path, 'rb').read()
    got = dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    rec = dict(url=url, fetched_utc=got, raw_sha256=hashlib.sha256(data).hexdigest(), says=says)
    if line:
        rec['raw_lines'] = line
    return rec
