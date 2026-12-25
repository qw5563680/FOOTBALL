"""照评论里写的办法，从评论原文把 7 份草稿还原出来，逐份对 SHA256。用法：unpack.py <评论原文> <输出目录（新建的空目录）> [原文件…用来逐字节比]"""
import base64
import gzip
import hashlib
import os
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
outdir = sys.argv[2]
orig = {os.path.basename(p): open(p, "rb").read() for p in sys.argv[3:]}
heads = re.findall(r"^=== 文件 (\S+) ｜原文 (\d+) 字节 ｜SHA256 ([0-9a-f]{64}) ===$", text, flags=re.M)
print("找到", len(heads), "份")
ok = 0
for name, n, sha in heads:
    assert re.fullmatch(r"[A-Za-z0-9_.]+\.json", name), name
    seg = text.split(f"=== 文件 {name} ｜", 1)[1].split("===\n", 1)[1].split(f"\n=== 完 {name} ===", 1)[0]
    raw = gzip.decompress(base64.b64decode("".join(seg.split()), validate=True))
    good = len(raw) == int(n) and hashlib.sha256(raw).hexdigest() == sha and (name not in orig or orig[name] == raw)
    ok += good
    open(os.path.join(outdir, name), "wb").write(raw)
    print(" ", name, len(raw), sha[:16], "对" if good else "不对")
print("全对" if ok == len(heads) == 7 else "有不对的")
