"""「缺的人平时踢多少」（T263 第五样）在「不拉开」底下还值多少（T269 定下 d 以后重量一遍）。
学法和程序一样（b 类），出预测时照旧再拉 / 不拉，各算一份；杯赛那一半借联赛学到的十四格（六列连记号），和单子一样。
和 stack6.py 放在同一个文件夹。用法（PYTHONPATH=src）：abs6.py <放 asof.npz、base_q268.pkl 的目录> <abs_table.py 出的 table.pkl> <第几份> <共几份> <输出> <0 不带动力 | 3 三样动力都带>"""
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
home, table, part, parts, out, stage = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], int(sys.argv[6])
SRC = (here / "stack6.py").read_text(encoding="utf-8").split("SETS = {")[0]
line = 'home, part, parts, out, clock = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]'
assert SRC.count(line) == 1
exec(compile(SRC.replace(line, 'clock = "month"'), "stack6 前半", "exec"))
Z = pickle.load(open(table, "rb")); names = list(Z["names"]); k = len(names)
where = {m[0]: i for i, m in enumerate(Z["meta"])}; order = np.array([where[x] for x in A["ids"]]); take = np.column_stack((2 * order, 2 * order + 1)).ravel()
P = Z["personnel"].astype(float)[take]; assert (np.asarray(Z["league"], bool)[take] == L).all(); usual0 = Z["usual"]; print("人员列", P.shape, "平常值", round(usual0, 3), flush=True); del Z
NOW = ["absence_own_known", "absence_other_known", "lineup_own_known", "lineup_other_known", "expected_own_attack", "expected_other_defense"]
TODAY = ["own_today_attack_known", "other_today_defense_known", "own_today_attack", "other_today_defense"]
NEW = ["own_absent_minutes_known", "other_absent_minutes_known", "own_absent_minutes", "other_absent_minutes"]
at = lambda group: [names.index(x) for x in group]
own_, other, flag, oflag = (names.index(x) for x in ("own_absent_minutes", "other_absent_minutes", "own_absent_minutes_known", "other_absent_minutes_known"))
known = P[:, flag] == 1; raw = P.copy(); raw[:, own_] -= usual0 * P[:, flag]; raw[:, other] += usual0 * P[:, oflag]
ALL = NOW + TODAY + NEW
VARIANTS = {"不看缺阵": (ALL, []), "只有猜首发": (TODAY + NEW, NOW), "附一不带第五样": (NEW, NOW + TODAY), "单子写的（五样）": ([], ALL), "只看缺的人踢多少": (NOW + TODAY, NEW), "人员整块不要": (names, [])}
train_, exam_, bound = columns(1, [0, 1], stage); res = []
with threadpool_limits(limits=1):
    for i, M in enumerate(pd.date_range("2024-01-01", "2025-07-01", freq="MS")):
        if i % parts != part: continue
        t = time.time(); B = BASE[str(M)[:10]]; X = spread_out(B); lo = np.datetime64(M); hi = np.datetime64(M + pd.offsets.MonthBegin(1)); test = (ko >= lo) & (ko < hi); before = (ko < lo) & np.isfinite(X["offset"])
        W = np.exp2(-((lo - ko) / np.timedelta64(1, "D")) / 730); g = goals[test[::2]]; d, rho = B["spread"]; level = X["level"][test].reshape(-1, 2)
        usual = -raw[known & before, own_].mean(); Q = raw.copy(); Q[:, own_] += usual * P[:, flag]; Q[:, other] -= usual * P[:, oflag]
        both = known[0::2] & known[1::2]; row = dict(month=str(M)[:7], rows=np.flatnonzero(test[::2]), listed=both[test[::2]], missing=-raw[test, own_].reshape(-1, 2), spread=(d, rho), usual=usual, coef={}, rate={})
        for name, (off, borrow) in VARIANTS.items():
            rate = np.full(n, np.nan); lent = None
            for dom in (True, False):
                F = Q.copy(); F[:, at(off)] = 0; a, b = before & (L == dom), test & (L == dom); plus = np.zeros(n)
                if borrow and not dom: plus = F[:, at(borrow)] @ lent; F[:, at(borrow)] = 0
                c = _fit_correction(np.column_stack((train_[a], F[a])).astype(float), truth[a], W[a], (X["offset"] + plus)[a], X["strength"][a], A["shortage"][a], variant="t157-b", league=dom, ratio_columns=bound, form_columns=2 * bound, positive_tail=8).slopes
                rate[b] = (X["offset"] + plus)[b] + np.column_stack((exam_[b], F[b])) @ c; c = c[-k:].copy()
                if dom: lent = c[at(borrow)].copy()
                row["coef"][name, dom] = c
            for way, spread in (("照旧拉", d), ("不拉", 1)): row[f"{name}｜{way}"] = losses(rate[test].reshape(-1, 2), level, spread, rho, g)[0].astype(np.float32)
        res.append(row); pickle.dump(dict(names=names, months=res), open(out, "wb"))
        print(row["month"], int(test.sum() // 2), "两边有名单", int(row["listed"].sum()), "平常值", round(usual, 3), [round(100 * float(row["coef"]["单子写的（五样）", True][j]), 2) for j in (own_, other)], round(time.time() - t), "秒", flush=True)
