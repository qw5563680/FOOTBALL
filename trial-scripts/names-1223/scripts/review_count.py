"""数 apif_identity_review.csv：行数、按列分。只读。用法：review_count.py <csv>"""
import collections, csv, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
print("列", list(rows[0].keys())[:14]); print("行数", len(rows))
for col in list(rows[0].keys()):
    vals = collections.Counter(r[col] for r in rows)
    if 1 < len(vals) <= 12: print(col, vals.most_common(12))
