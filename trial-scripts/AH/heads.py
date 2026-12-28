"""老赛季的赔率文件里有没有亚洲让球的几列：逐个文件数一遍。用法 heads.py <附件.zip>"""
import collections, csv, io, re, sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
want = ["AHh", "AvgAHH", "AvgAHA", "MaxAHH", "B365AHH", "PAHH", "AHCh", "AvgCAHH", "AvgCAHA", "MaxCAHH", "B365CAHH", "PCAHH", "BFECAHH"]
for n in sorted(z.namelist()):
    m = re.search(r"/([A-Z0-9]+)-(\w+)_.*\.csv$", n)
    if not m or not z.getinfo(n).file_size: continue
    text = z.read(n).decode("utf-8-sig", errors="replace")
    rows = [r for r in csv.DictReader(io.StringIO(text)) if (r.get("HomeTeam") or r.get("Home"))]
    head = rows[0].keys() if rows else ()
    got = {k: sum(1 for r in rows if (r.get(k) or "").strip()) for k in want if k in head}
    print(m[1], m[2], len(rows), got or "没有让球列")
