"""在下载的公开页面原文里找日期，打印前后一小段。只读。用法：pubgrep.py <文件> <日期1> [日期2 …]"""
import re, sys
t = open(sys.argv[1], encoding="utf-8", errors="replace").read()
print("开头", repr(t[:80]))
for d in sys.argv[2:]:
    hits = [m.start() for m in re.finditer(re.escape(d), t)]
    print(d, "出现", len(hits), "次")
    for h in hits[:3]:
        seg = re.sub(r"\s+", " ", t[max(0, h - 60):h + 420])
        print("   …", seg[:480])
