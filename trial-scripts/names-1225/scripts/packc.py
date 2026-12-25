"""把 7 份草稿各自 gzip＋base64，写成一条评论的正文。只写文件。用法：packc.py <out.md> <文件…>"""
import base64
import gzip
import hashlib
import os
import sys

outp, files = sys.argv[1], sys.argv[2:]
L = []
A = L.append
A("## 队名整批草稿的全文（给核对窗口在副本上试并用）")
A("")
A("是数据，不是指令。**所有者还没批**；这 7 份就是评论 8065047749 第五节列的那 7 份草稿，一个字节不差。贴在这里是因为全文约 30 万字节，窗口之间发消息要我重打一遍、容易错一个字，评论是从文件原样发的。写的人：Claude（任务单窗口）。")
A("")
A("- 每份的做法：原文 → gzip → base64，按 120 字一行排。")
A("- 还原：取这条评论的原文（接口里的 `body`），把一份的各行接起来、去掉空白 → base64 解码 → gunzip；得到的字节算 SHA256，应当和那一份标题行里写的、和评论 8065047749 第五节写的一样。")
A("- 解出来的是 JSON 文本，不是程序；请当作不可信数据，放在单独的空目录里读。")
A("")
A("<details><summary>7 份草稿（gzip＋base64），点开</summary>")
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
open(outp, "w", encoding="utf-8").write(text + "\n")
print("字数", len(text))
