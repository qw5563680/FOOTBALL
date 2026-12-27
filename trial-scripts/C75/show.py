"""把取回来的网页去掉标签，按给的关键词把前后一小段原话印出来（只读）。用法：show.py <page.html> <每段前后多少字> <关键词>…"""
import html, re, sys
raw = open(sys.argv[1], "rb").read().decode("utf-8", "replace"); span = int(sys.argv[2]); keys = sys.argv[3:]
raw = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", raw)
m = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw); print("标题：", html.unescape(m.group(1)).strip()[:160] if m else "（没有）")
text = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw)))
print("正文字数", len(text))
seen = []
for k in keys:
    hits = [x.start() for x in re.finditer(re.escape(k), text, flags=re.I)]
    print(f"「{k}」{len(hits)} 处")
    for p in hits[:2]:
        if any(abs(p - q) < span for q in seen): continue
        seen.append(p); print("   …" + text[max(0, p - span): p + span] + "…")
