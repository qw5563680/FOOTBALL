# 抽查：帮手给的原话在不在我自己取回来的网页里。断网、-I 跑；网页当不可信数据，只做文字比对。
# 用法：spot_check.py <agent_out.json> <取回来的目录> <输出 json>
import html, json, os, re, sys, unicodedata
def text_of(raw):
    for enc in ("utf-8", "gb18030"):
        try: s = raw.decode(enc); break
        except Exception: s = raw.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s); s = re.sub(r"(?s)<[^>]+>", " ", s); s = html.unescape(s)
    s = re.sub(r"\[\s*\d+\s*\]", "", s); s = unicodedata.normalize("NFKC", s).replace("\u2013", "-").replace("\u2212", "-").replace("\u2019", "'")
    return re.sub(r"\s+", " ", s)
def nq(q):
    q = unicodedata.normalize("NFKC", q).replace("\u2013", "-").replace("\u2212", "-").replace("\u2019", "'"); return re.sub(r"\s+", " ", q).strip()
j = {o["no"]: o for o in json.load(open(sys.argv[1], encoding="utf-8"))}; out = []
for f in sorted(os.listdir(sys.argv[2]), key=lambda x: tuple(map(int, x[:-5].split("_")))):
    no, k = map(int, f[:-5].split("_")); src = j[no]["sources"][k]; raw = open(os.path.join(sys.argv[2], f), "rb").read()
    if not raw: out.append((no, k, "没取到", 0, 0, src["url"][:60])); continue
    t = text_of(raw); tl = t.casefold(); q = nq(src["quote"])
    cells = [c.strip() for c in q.split(" / ") if c.strip()]
    hit = sum(c.casefold() in tl for c in cells); whole = q.casefold() in tl
    squeeze = lambda x: re.sub(r"[\s\W_]+", "", x.casefold())
    loose = sum(squeeze(c) in squeeze(t) for c in cells)
    out.append((no, k, "整句在" if whole else ("每格都在" if hit == len(cells) else ("去掉空格标点后都在" if loose == len(cells) else "对不上")), hit, len(cells), src["url"][:70]))
for o in out: print(*o)
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
