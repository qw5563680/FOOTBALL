"""把存着的每一份十四场报告用这份程序重出一遍，记下指纹和每一场最后那一格的词。只读。rerender.py <文件夹> <出口>"""
import hashlib, json, sys
from pathlib import Path
from zucai.report import sfc as report
out = {}
for p in sorted(Path(sys.argv[1]).glob("sfc~*sfc.json")):
    doc = json.loads(p.read_bytes()); batch = doc.get("forecast_batch") or {}
    try: text = report._markdown(doc).decode()
    except Exception as exc: out[p.name] = dict(error=f"{type(exc).__name__}: {exc}"[:120]); continue
    rows = {l.split("|")[1]: l.split("|")[-2] for l in text.splitlines() if l.startswith("|") and l.split("|")[1].isdigit()}
    rest = "\n".join("|".join(l.split("|")[:-2]) if l.startswith("|") and l.split("|")[1].isdigit() else l for l in text.splitlines())
    out[p.name] = dict(sha=hashlib.sha256(text.encode()).hexdigest(), rest=hashlib.sha256(rest.encode()).hexdigest(), words=rows, model=batch.get("formal_model"), version=batch.get("formal_model_version"), had=bool(batch))
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print(len(out), sum("error" in v for v in out.values()))
