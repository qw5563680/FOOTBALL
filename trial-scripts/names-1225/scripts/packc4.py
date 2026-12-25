"""把后加的 4 条草稿、收到的 4 行、两份脚本各自 gzip＋base64，接在说明后面写成一条评论的正文。只写文件。
用法：packc4.py <说明 md> <out.md> <文件…>"""
import base64
import gzip
import hashlib
import os
import sys

headp, outp, files = sys.argv[1], sys.argv[2], sys.argv[3:]
L = open(headp, encoding="utf-8").read().rstrip("\n").split("\n")
A = L.append
A("")
A("<details><summary>4 份文件（gzip＋base64），点开</summary>")
A("")
A("```text")
for p in files:
    raw = open(p, "rb").read()
    b64 = base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)).decode()
    name = os.path.basename(p)
    A(f"=== 文件 {name} ｜原文 {len(raw)} 字节 ｜SHA256 {hashlib.sha256(raw).hexdigest()} ===")
    L.extend(b64[i:i + 120] for i in range(0, len(b64), 120))
    A(f"=== 完 {name} ===")
A("```")
A("")
A("</details>")
text = "\n".join(L)
assert "\t" not in text
open(outp, "w", encoding="utf-8").write(text + "\n")
print("字数", len(text))
