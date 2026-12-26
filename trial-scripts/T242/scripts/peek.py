import json, sys, pathlib
d = pathlib.Path(sys.argv[1])
rows = [json.loads(l) for l in (d / 'draws-2026.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
print('2026 年行数', len(rows))
r = rows[-1]
def shape(v, depth=0):
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in list(v.items())[:40]}
    if isinstance(v, list):
        return [shape(v[0], depth + 1), f'…共{len(v)}'] if v else []
    s = str(v)
    return s[:40]
print(json.dumps(shape(r), ensure_ascii=False, indent=1)[:3500])
