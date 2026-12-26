"""看补采日志长什么样：每行去掉时间戳以后，把数字抹成 N，数各种样子的行有几行。只读。用法 log_shape.py <日志>"""
import re, sys, collections
c = collections.Counter(); ex = {}
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.\d+Z (.*)$", line.rstrip("\n"))
    body = m.group(2) if m else line.rstrip("\n")
    body = re.sub(r"[A-Za-z]:\\\S+|/home/\S+|/Users/\S+", "<路径>", body)
    k = re.sub(r"[0-9a-f]{12,}", "H", body); k = re.sub(r"\d+", "N", k)[:110]
    c[k] += 1; ex.setdefault(k, body[:200])
print("不同样子", len(c))
for k, n in c.most_common(45): print(n, "|", ex[k][:170])
