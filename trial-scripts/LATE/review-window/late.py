"""「知道真首发，最多能好多少」（临场第 ① 步，量天花板）。审查窗口自己的一条路，和经理的程序路分开写。
每个月 1 号用当时已知的比赛重学（T268 的底，近况动力全带，最后几格系数只许 0 以上，和程序一样），考 2024-01 到 2025-07，只用 2025-08 以前的比赛。
同一场、同一刻，猜的 11 人和真的 11 人两份都由程序自己算好（table_real.py），真首发是赛后才知道的，只为了量，不进模型。
和 stack6.py 放同一个文件夹。用法（PYTHONPATH=src）：late.py <放 asof.npz、base_q268.pkl 的目录> <table_real.pkl> <第几份> <共几份> <输出>"""
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
home, table, part, parts, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
SRC = (here / "stack6.py").read_text(encoding="utf-8").split("SETS = {")[0]
line = 'home, part, parts, out, clock = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]'
assert SRC.count(line) == 1
exec(compile(SRC.replace(line, 'clock = "month"'), "stack6 前半", "exec"))
Z = pickle.load(open(table, "rb")); names = list(Z["names"]); k = len(names); TAIL = 8
where = {m[0]: i for i, m in enumerate(Z["meta"])}; order = np.array([where[x] for x in A["ids"]]); take = np.column_stack((2 * order, 2 * order + 1)).ravel()
P = Z["personnel"].astype(float)[take]; assert (np.asarray(Z["league"], bool)[take] == L).all(); usual0 = Z["usual"]; REAL = Z["real"]; zm = Z["meta"]
cells = [(REAL.get((zm[i][0], zm[i][5])) or {}, REAL.get((zm[i][0], zm[i][6])) or {}) for i in order]; del Z
def value(cell, who, ruler, axis=None):
    v = (cell.get(who) or {}).get(ruler)
    v = v if axis is None or v is None else v[axis]
    return np.nan if v is None else float(v)
def pull(who, ruler, axis=None):
    own = np.array([value(c, who, ruler, axis) for pair in cells for c in pair]); return own, own.reshape(-1, 2)[:, ::-1].ravel()
at = lambda *group: [names.index(x) for x in group]
C = {}
for who in ("real", "guess"):
    C[who] = {"expected_own_attack": pull(who, "players", 0)[0], "expected_other_defense": -pull(who, "players", 1)[1], "own_today_attack": pull(who, "pitch", 0)[0], "other_today_defense": -pull(who, "pitch", 1)[1]}
M = {who: pull(who, "minutes") for who in ("real", "guess")}
FLAG = {"expected_own_attack": ("absence_own_known", "lineup_own_known"), "expected_other_defense": ("absence_other_known", "lineup_other_known"), "own_today_attack": ("own_today_attack_known",), "other_today_defense": ("other_today_defense_known",)}
for x in C["guess"]:  # 猜的那份和程序训练表里的对得上，才说明真的那份也是同一把尺子
    j = names.index(x); used = (P[:, names.index(FLAG[x][-1])] == 1) & np.isfinite(C["guess"][x]); gap = np.abs(P[used, j] - C["guess"][x][used]); print(x, "对得上的行", int(used.sum()), "最大差", float(gap.max()) if used.any() else None, flush=True)
own_, other, flag, oflag = (names.index(x) for x in ("own_absent_minutes", "other_absent_minutes", "own_absent_minutes_known", "other_absent_minutes_known"))
known = P[:, flag] == 1; raw = P.copy(); raw[:, own_] -= usual0 * P[:, flag]; raw[:, other] += usual0 * P[:, oflag]
same = np.array([np.nan if c.get("same") is None else c["same"] for pair in cells for c in pair]); has = np.array([c.get("real_n") == 11 for pair in cells for c in pair])
lent14 = at("absence_own_known", "absence_other_known", "lineup_own_known", "lineup_other_known", "expected_own_attack", "expected_other_defense", "own_today_attack_known", "other_today_defense_known", "own_today_attack", "other_today_defense", "own_absent_minutes_known", "other_absent_minutes_known", "own_absent_minutes", "other_absent_minutes")
def swap(Q, rows, unlisted):
    """把猜的那四格换成真的；unlisted：没有缺阵名单的也打开。"""
    F = Q.copy()
    for x, v in C["real"].items():
        ok = rows & np.isfinite(v) & (unlisted | (Q[:, names.index(FLAG[x][-1])] == 1)); F[ok, names.index(x)] = v[ok]
        for f in FLAG[x]: F[ok, names.index(f)] = 1.0
    return F
def ruler(before):
    """今天首发的十一个人平时踢多少：两边各一格，减训练行的平常值；另带两格「有没有」。"""
    o, t = M["real"]; mean = np.nanmean(o[before]); return np.column_stack((np.isfinite(o), np.isfinite(t))).astype(float), np.column_stack((np.where(np.isfinite(o), o - mean, 0), np.where(np.isfinite(t), mean - t, 0)))
train_, exam_, bound = columns(1, [0, 1], 3); res = []; every = np.ones(n, bool)
with threadpool_limits(limits=1):
    for i, Mth in enumerate(pd.date_range("2024-01-01", "2025-07-01", freq="MS")):
        if i % parts != part: continue
        t = time.time(); B = BASE[str(Mth)[:10]]; X = spread_out(B); lo = np.datetime64(Mth); hi = np.datetime64(Mth + pd.offsets.MonthBegin(1)); test = (ko >= lo) & (ko < hi); before = (ko < lo) & np.isfinite(X["offset"])
        W = np.exp2(-((lo - ko) / np.timedelta64(1, "D")) / 730); g = goals[test[::2]]; d, rho = B["spread"]; level = X["level"][test].reshape(-1, 2)
        usual = -raw[known & before, own_].mean(); Q = raw.copy(); Q[:, own_] += usual * P[:, flag]; Q[:, other] -= usual * P[:, oflag]
        T = swap(Q, every, True); rf, rv = ruler(before); none = np.zeros((n, 0))
        # 名字: (训练用的人员格, 出预测用的人员格, 另加的「有没有」, 另加的值)
        SET = {"猜的": (Q, Q, none, none), "真的，照猜的学、要有名单": (Q, swap(Q, test, False), none, none), "真的，照猜的学、不要求名单": (Q, swap(Q, test, True), none, none),
               "真的，学也用真的": (T, T, none, none), "猜的＋真首发平时踢多少": (Q, Q, rf, rv), "真的＋真首发平时踢多少": (T, T, rf, rv)}
        row = dict(month=str(Mth)[:7], rows=np.flatnonzero(test[::2]), has=has[test].reshape(-1, 2), listed=known[test].reshape(-1, 2), same=same[test].reshape(-1, 2), real_minutes=M["real"][0][test].reshape(-1, 2), guess_minutes=M["guess"][0][test].reshape(-1, 2), coef={})
        for name, (S, E, ef, ev) in SET.items():
            m = ev.shape[1]; cut = k - TAIL; join = lambda tr, F: np.column_stack((tr, F[:, :cut], ef, F[:, cut:], ev)).astype(float); width = train_.shape[1]
            cell = np.array([j if j < cut else j + m for j in lent14] + list(range(cut, cut + m)) + list(range(k + m, k + 2 * m)), int); rate = np.full(n, np.nan); lent = None
            tr_all, ex_all = join(train_, S), join(exam_, E)
            for dom in (True, False):
                a, b = before & (L == dom), test & (L == dom); G, H, plus_a, plus_b = tr_all[a], ex_all[b], 0.0, 0.0
                if not dom:
                    plus_a, plus_b = G[:, width + cell] @ lent, H[:, width + cell] @ lent; G = G.copy(); H = H.copy(); G[:, width + cell] = 0; H[:, width + cell] = 0
                c = _fit_correction(G, truth[a], W[a], X["offset"][a] + plus_a, X["strength"][a], A["shortage"][a], variant="t157-b", league=dom, ratio_columns=bound, form_columns=2 * bound, positive_tail=TAIL + m).slopes
                rate[b] = X["offset"][b] + plus_b + H @ c
                if dom: lent = c[width + cell].copy(); row["coef"][name] = c[width:].copy()
            for way, spread in (("照旧拉", d), ("不拉", 1)): row[f"{name}｜{way}"] = losses(rate[test].reshape(-1, 2), level, spread, rho, g)[0].astype(np.float32)
        res.append(row); pickle.dump(dict(names=names, months=res), open(out, "wb")); both = row["has"].all(1)
        print(row["month"], int(test.sum() // 2), "两边都有真首发", int(both.sum()), "猜对", round(float(np.nanmean(row["same"])), 2), "平时踢多少的系数", np.round(row["coef"]["猜的＋真首发平时踢多少"][-2:], 3), round(time.time() - t), "秒", flush=True)
