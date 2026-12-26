import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:30]); s = s.replace(a, b)
rep1("  - 01-06 西国王杯、01-08 到 01-10 英足总杯那 10 场，开球以前在库里。", "  - 西国王杯 01-06、01-07 那 3 场和英足总杯 01-08 到 01-10 那 7 场，开球以前在库里。")
rep1("Claude 的 8 份（`blocked.py`、`stuck.py`、`unmarked.py`、`jc_side.py`、`review_reasons.py`、`revoked.py`、`union_cov.py`、`fix1.py`），用的是", "Claude 数数用的 7 份（`blocked.py`、`stuck.py`、`unmarked.py`、`jc_side.py`、`review_reasons.py`、`revoked.py`、`union_cov.py`），用的是")
open(sys.argv[2], "w", encoding="utf-8").write(s); print("字", len(s))
