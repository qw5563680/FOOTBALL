"""网页去标签、挑出带某个词的行：python3 -I txt.py <html> <正则> [前后各几行]"""
import html, re, sys
t = open(sys.argv[1], encoding='utf-8', errors='replace').read(); n = int(sys.argv[3]) if len(sys.argv) > 3 else 0
t = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', t, flags=re.S); L = [x.strip() for x in html.unescape(re.sub(r'<[^>]+>', '\n', t)).split('\n') if x.strip()]
last = -1
for i, x in enumerate(L):
    if re.search(sys.argv[2], x):
        for j in range(max(last + 1, i - n), min(len(L), i + n + 1)): print(j, L[j][:420]); last = j
