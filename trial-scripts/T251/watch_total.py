"""只读：隔一会儿把 Actions 附件整份列一遍，记 GitHub 报的总数、列出来的个数、有没有重号、已过到期时间还列着的个数、编号的指纹。
用法：watch_total.py <输出.tsv> <一共几分钟> <两遍之间隔几秒>"""
import hashlib, json, subprocess, sys, time
from datetime import datetime, timezone

out, minutes, gap = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
R = "repos/qw5563680/FOOTBALL/actions/artifacts?per_page=100&page="
end = time.time() + minutes * 60


def page(n):
    r = subprocess.run(["gh", "api", R + str(n)], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr[:200])
    return json.loads(r.stdout)


with open(out, "a", encoding="utf-8") as f:
    while time.time() < end:
        start = datetime.now(timezone.utc)
        try:
            totals, rows, dup, n = [], {}, 0, 1
            while True:
                d = page(n)
                totals.append(d["total_count"])
                for a in d["artifacts"]:
                    dup += a["id"] in rows
                    rows[a["id"]] = a["expires_at"]
                if len(d["artifacts"]) < 100:
                    break
                n += 1
            now = datetime.now(timezone.utc)
            late = sum(e < start.strftime("%Y-%m-%dT%H:%M:%SZ") for e in rows.values())
            sig = hashlib.sha256(",".join(map(str, sorted(rows))).encode()).hexdigest()[:10]
            f.write("\t".join(map(str, [start.strftime("%H:%M:%S"), now.strftime("%H:%M:%S"), min(totals), max(totals), len(rows), min(totals) - len(rows), dup, late, len(d["artifacts"]), sig])) + "\n")
        except Exception as exc:
            f.write(f"{start:%H:%M:%S}\t出错\t{type(exc).__name__}\n")
        f.flush()
        time.sleep(gap)
