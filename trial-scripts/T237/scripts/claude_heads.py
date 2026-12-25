import csv, sys, pathlib
for p in sorted(pathlib.Path(sys.argv[1]).glob("*.csv")):
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    print(f"== {p.name}: {len(rows)-1} 行")
    print("   列:", ",".join(rows[0])[:300] if rows else "(空)")
    if len(rows) > 1:
        print("   例:", ",".join(rows[1])[:260])
