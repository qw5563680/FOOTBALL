"""加试（所有者 12-19 02:3x「发核对窗口」）：在 rules3.py 上只改一处——第 ① 条（联赛、国家对得上）也查 a（时间撞车），48、24 小时各数一遍。
原说明：「换了联赛、换了赛事还是同一支队」让程序自己认的三条规矩（任务单窗口 12-18 20:07 的提议），断网只读数一遍。
usage: PYTHONPATH=<主干>/src python rules3.py DB ARCHIVE OUT_JSON [EXTRA_ALIASES_JSON]
- 「已有对照」= 对照表里生效的条目（status approved 或 auto_verified，照 fd_ingest._canonical）；「所有者批过的」= status approved。
- 键：apif / fdorg 用接口队号；fd 用原名，照 fd_ingest.normalize_team 归一。
- 赛事 B 里没有生效对照、落成临时身份（apif:team:N、fdorg:team:N）或 fd 原名队（库里以原名建的队）的，按三条规矩分类：
  ① B 是联赛（competition_kind = league），国家对得上 → 自己认；
  ② B 是杯赛、欧战、其他俱乐部赛事：先过 ③，再查 a（并到 T 以后，T 有两场开球相隔不到 24/48 小时；同一场比赛在两个来源各一行的不算）；
     b（淘汰后又出现）数不了（库里没有轮次），只报 a；
  ③ 国家对不上：照 apif_identity_guard.CompetitionGeography.legacy_reason（来源 = 该键有生效对照的赛事）。
  国家队赛事（competition_kind = national）三条里没写到，单列，另报照 ② 会怎样。
- 「同一场比赛两行」：counterpart_id 互相指着；或来源不同、开球相差不超过 3 小时；或对手是同一行、开球相差不超过 3 小时。"""
import csv, json, sqlite3, sys, time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from zucai.identity_inventory import inventory
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.sources.apif_identity_guard import load_geography
from zucai.sources.fd_ingest import _canonical, normalize_team

t0 = time.monotonic()
DB, ARCHIVE, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
EXTRA = json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv) > 4 else {}
REPO = Path(__import__("zucai").__file__).resolve().parents[2]
FILES = {"apif": "api_football.json", "fdorg": "football_data_org.json", "fd": "football_data_co_uk.json"}
ALIASES = {s: json.loads((REPO / "data/team_aliases" / f).read_bytes()) for s, f in FILES.items()}
db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
geo = load_geography()
P = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
kind = {}
K = lambda lg: kind.setdefault(lg, competition_kind(lg))

teams = {i: (n, json.loads(a)) for i, n, a in db.execute("select id,name,aliases from teams")}
by_name = defaultdict(set)
for i, (n, labels) in teams.items():
    if not n.startswith(("apif:", "fdorg:")):
        for x in [n, *labels]:
            by_name[normalize_team(x).casefold()].add(i)
M = {}
team_games = defaultdict(list)
for mid, src, lg, h, a, ko, st, cp in db.execute(
        "select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id from matches"):
    M[mid] = dict(src=src, lg=lg, h=h, a=a, ko=P(ko), kos=ko, st=st, cp=cp)
    if st != "cancelled":
        team_games[h].append(mid); team_games[a].append(mid)
claimed = defaultdict(set)
for mid, m in M.items():
    if m["cp"]:
        claimed[mid].add(m["cp"]); claimed[m["cp"]].add(mid)


def active(src, lg, key):
    try:
        return _canonical(ALIASES[src], lg, key)
    except ValueError:
        return None


def status(src, lg, key):
    e = ALIASES[src].get(lg, {}).get(key)
    return e.get("status") if isinstance(e, dict) else None


# 每个键在哪些赛事有生效对照
borrow = defaultdict(dict)  # (src,key) -> {league: canonical}
for src, al in ALIASES.items():
    for lg, entries in al.items():
        for key in entries:
            c = active(src, lg, key)
            if c:
                borrow[src, key if src != "fd" else normalize_team(key)][lg] = c


def close_pairs(group, others, hours):
    out = []
    lim = hours * 3600
    others = sorted(others, key=lambda m: M[m]["ko"])
    import bisect
    kos = [M[m]["ko"] for m in others]
    for g in group:
        if M[g]["st"] == "cancelled":
            continue
        lo = bisect.bisect_left(kos, M[g]["ko"] - lim); hi = bisect.bisect_right(kos, M[g]["ko"] + lim)
        for o in others[lo:hi]:
            if o != g and abs(M[o]["ko"] - M[g]["ko"]) < lim and not same_game_pair(g, o):
                out.append((g, o, round(abs(M[o]["ko"] - M[g]["ko"]) / 3600, 1)))
    return out


def same_game_pair(g, o):
    a, b = M[g], M[o]
    if o in claimed[g]:
        return True
    if abs(a["ko"] - b["ko"]) <= 3 * 3600:
        if a["src"] != b["src"]:
            return True
        opp_a = {a["h"], a["a"]}; opp_b = {b["h"], b["a"]}
        return len(opp_a & opp_b) == 2
    return False


def t_rows(canonical):
    return by_name.get(normalize_team(canonical).casefold(), set())


def classify(src, key, lg, group, t_exclude=None, extra=()):
    """group = 这一组比赛（赛事 lg 里这个键的场次）；返回 (类别, 细节)。"""
    sources = {a: c for a, c in borrow.get((src, key), {}).items() if a != lg}
    if not sources:
        return "没处可借", {}
    Ts = set(normalize_team(c) for c in sources.values())
    if len(Ts) > 1:
        return "对照互相矛盾", dict(T=sorted(Ts), from_=sources)
    T = next(iter(Ts))
    rows = t_rows(T)
    if len(rows) != 1:
        return "T 不在库里或不唯一", dict(T=T, rows=sorted(rows))
    trow = next(iter(rows))
    reason = geo.legacy_reason(src, lg, list(sources))
    det = dict(T=T, trow=trow, from_=sorted(sources), kind=K(lg))
    if src == "fd" and reason and "未登记" in reason:
        # fd 的赛事在登记里没写国家：借同名赛事在 apif 登记里的国家另算一份（只作对照）
        det["geo_strict"] = reason
        reason = geo.legacy_reason("apif", lg, list(sources))
        det["geo_fallback"] = reason or "同一国家"
    if reason:
        det["geo"] = reason
        return "③国家对不上", det
    gs = set(group)
    if K(lg) == "league":
        # 加试：① 也查 a（照 ② 同一种查法）
        others = sorted({m for m in [*team_games[trow], *extra] if m not in gs and M[m]["st"] != "cancelled"})
        a24, a48 = close_pairs(group, others, 24), close_pairs(group, others, 48)
        det["a24"], det["a48"] = a24, a48
        det["n_a24"], det["n_a48"] = len(a24), len(a48)
        return ("①没过a" if a48 else "①自己认"), det
    others = sorted({m for m in [*team_games[trow], *extra] if m not in gs and M[m]["st"] != "cancelled"})
    a24, a48 = close_pairs(group, others, 24), close_pairs(group, others, 48)
    det["a24"], det["a48"] = a24[:5], a48[:5]
    det["n_a24"], det["n_a48"] = len(a24), len(a48)
    prefix = "国家队赛事（规矩没写到）照②：" if K(lg) == "national" else "②"
    return prefix + ("没过a" if a48 else "过了两样"), det


# 一、现在的临时身份按 (来源, 键, 赛事) 分组
apif_ids = {}
for r in csv.DictReader((ARCHIVE / "state/audit/apif_identity_matches.csv").open(encoding="utf-8")):
    apif_ids["apif:" + r["provider_match_id"]] = (r["home_provider_id"], r["away_provider_id"])
groups = defaultdict(list)  # (src,key,lg) -> [mid]
for mid, m in M.items():
    for side in ("h", "a"):
        n = teams[m[side]][0]
        if n.startswith("apif:team:") and m["src"] == "apif":
            groups["apif", n.split(":")[2], m["lg"]].append(mid)
        elif n.startswith("fdorg:team:") and m["src"] == "fdorg":
            groups["fdorg", n.split(":")[2], m["lg"]].append(mid)
        elif m["src"] == "fd" and not teams[m[side]][1] and all(ord(ch) < 128 for ch in n):
            groups["fd", normalize_team(n), m["lg"]].append(mid)

key_all = defaultdict(set)
for (src, key, lg), g in groups.items():
    key_all[src, key] |= set(g)

# 二、体检的数法（identity_inventory.split_counts，只管 apif）
inv = inventory(db, ALIASES["apif"])
split_by = Counter(); split_games_by = Counter()
for (src, key, lg), g in groups.items():
    if src == "apif" and inv.temporary.get(key) in inv.split:
        split_by[lg] += 1; split_games_by[lg] += len(set(g))
out = dict(db=DB, code=str(REPO), inventory=inv.counts(), inventory_by_league=dict(
    sorted(((lg, [split_by[lg], split_games_by[lg]]) for lg in split_by), key=lambda kv: -kv[1][1])))

# 三、逐组分类
res = []
for (src, key, lg), g in groups.items():
    g = sorted(set(g))
    if active(src, lg, key):
        cls, det = "B 已有生效对照、还没并（等合并）", {}
    else:
        cls, det = classify(src, key, lg, g, extra=key_all[src, key])
    res.append(dict(src=src, key=key, lg=lg, kind=K(lg), n=len(g), cls=cls, **{k: v for k, v in det.items() if k in ("T", "from_", "geo", "geo_strict", "geo_fallback", "n_a24", "n_a48", "trow", "a24", "a48")}))
    if cls in ("①自己认", "①没过a"):
        res[-1]["a24"], res[-1]["a48"] = det.get("a24", []), det.get("a48", [])
summary = defaultdict(lambda: [0, 0])
for r in res:
    summary[r["src"], r["cls"]][0] += 1; summary[r["src"], r["cls"]][1] += r["n"]
out["groups_by_class"] = {f"{s}|{c}": v for (s, c), v in sorted(summary.items())}
ident = defaultdict(set)
for r in res:
    ident[r["src"], r["cls"]].add(r["key"])
out["identities_by_class"] = {f"{s}|{c}": len(v) for (s, c), v in sorted(ident.items())}
bylg = defaultdict(lambda: defaultdict(lambda: [0, 0]))
for r in res:
    if r["cls"] != "没处可借":
        bylg[r["cls"]][f"{r['src']}/{r['lg']}"][0] += 1; bylg[r["cls"]][f"{r['src']}/{r['lg']}"][1] += r["n"]
out["by_class_league"] = {c: dict(sorted(v.items(), key=lambda kv: -kv[1][1])) for c, v in bylg.items()}
out["non_trivial_groups"] = [r for r in res if r["cls"] not in ("没处可借",)]

# 四、留一法：所有者批过的（approved），另报 auto_verified
loo = defaultdict(Counter); loo_list = defaultdict(list)
for src, al in ALIASES.items():
    for lg, entries in al.items():
        for raw, e in entries.items():
            st = status(src, lg, raw)
            if st not in ("approved", "auto_verified"):
                continue
            key = raw if src != "fd" else normalize_team(raw)
            T = active(src, lg, raw)
            rows = t_rows(T)
            trow = next(iter(rows)) if len(rows) == 1 else None
            if src == "apif":
                grp = [m for m in team_games.get(trow, []) if M[m]["src"] == "apif" and M[m]["lg"] == lg
                       and key in apif_ids.get(m, ())]
            else:
                grp = [m for m in team_games.get(trow, []) if M[m]["src"] == src and M[m]["lg"] == lg]
            cls, det = classify(src, key, lg, grp)
            base_cls = "①自己认" if cls == "①没过a" else cls
            if base_cls in ("①自己认", "②过了两样") or base_cls.startswith("国家队") and base_cls.endswith("过了两样"):
                verdict = ("国家队（规矩没写到）照②：" if base_cls.startswith("国家队") else "") + ("认成同一个 T" if det["T"] == T else "认成别的队")
            elif cls == "没处可借":
                verdict = "没处可借"
            else:
                verdict = "不认：" + cls
            loo[st][verdict] += 1
            for th in (24, 48):
                v = "不认：①没过a" if base_cls == "①自己认" and det.get(f"n_a{th}") else verdict
                loo[f"{st}@{th}h"][v] += 1
                if v == "不认：①没过a":
                    loo_list[f"{st}@{th}h"].append(dict(src=src, lg=lg, key=raw, T=T, games=len(grp), n_a24=det.get("n_a24"), n_a48=det.get("n_a48"),
                                                        pairs=det.get(f"a{th}"), from_=det.get("from_")))
            if verdict != "认成同一个 T" and verdict != "没处可借":
                loo_list[st].append(dict(src=src, lg=lg, key=raw, T=T, verdict=verdict, games=len(grp), rule_T=det.get("T"),
                                         **{k: v for k, v in det.items() if k in ("from_", "geo", "n_a24", "n_a48", "a48")}))
out["leave_one_out"] = {k: dict(v) for k, v in loo.items()}
out["leave_one_out_list"] = loo_list

# 五、已知认错的 5 个
known = [("apif", "211", "亚冠乙"), ("apif", "532", "亚冠乙"), ("apif", "208", "荷兰杯"), ("apif", "196", "荷兰杯"), ("apif", "302", "日天皇杯")]
kn = {}
for src, key, lg in known:
    g = groups.get((src, key, lg))
    where = "临时身份"
    if not g:
        T = active(src, lg, key)
        rows = t_rows(T) if T else set()
        trow = next(iter(rows)) if len(rows) == 1 else None
        g = [m for m in team_games.get(trow, []) if M[m]["src"] == "apif" and M[m]["lg"] == lg and key in apif_ids.get(m, ())]
        where = f"已并在 {T}" if T else "库里这一组没有临时身份比赛"
        cls, det = classify(src, key, lg, g)
    else:
        cls, det = classify(src, key, lg, sorted(set(g)), extra=key_all[src, key])
    kn[f"{lg}/{key}"] = dict(where=where, active_in_B=status(src, lg, key), games=sorted(set(g)), cls=cls,
                             **{k: v for k, v in det.items() if k in ("T", "from_", "geo", "n_a24", "n_a48", "a24", "a48")})
out["known_wrong"] = kn
for mid in ("apif:412947", "apif:416036", "apif:412933"):
    m = M.get(mid)
    out.setdefault("kyoto_games", {})[mid] = m and dict(lg=m["lg"], ko=m["kos"], h=teams[m["h"]][0], a=teams[m["a"]][0], st=m["st"])

# 六、门槛：已批准正式身份自己的比赛，相隔 <24/<48/<72 小时（不算同一场两行）的对数
pairs = Counter(); examples = defaultdict(list)
for t, (n, _) in teams.items():
    if n.startswith(("apif:", "fdorg:")) or not any("\u4e00" <= ch <= "\u9fff" for ch in n):
        continue
    gs = sorted((m for m in team_games[t] if M[m]["st"] != "cancelled"), key=lambda m: M[m]["ko"])
    for i, x in enumerate(gs):
        for y in gs[i + 1:]:
            d = M[y]["ko"] - M[x]["ko"]
            if d >= 72 * 3600:
                break
            if same_game_pair(x, y):
                continue
            for h in (24, 48, 72):
                if d < h * 3600:
                    pairs[h] += 1
                    if h < 72 or len(examples[h]) < 8:
                        examples[h].append((n, x, M[x]["lg"], M[x]["kos"][:16], y, M[y]["lg"], M[y]["kos"][:16]))
out["threshold_pairs"] = dict(pairs); out["threshold_examples"] = examples

# 七、待批的几批（额外对照文件，格式 {src: {league: {key: canonical}}}）
pend = {}
for batch, entries in EXTRA.items():
    rows = []
    for src, lgs in entries.items():
        for lg, keys in lgs.items():
            for raw, T in keys.items():
                key = raw if src != "fd" else normalize_team(raw)
                g = sorted(set(groups.get((src, key, lg), [])))
                cls, det = classify(src, key, lg, g, extra=key_all[src, key]) if g else ("库里没有这一组临时身份比赛", {})
                rows.append(dict(src=src, lg=lg, key=raw, approved_T=T, games=len(g), cls=cls,
                                 rule_T=det.get("T"), agrees=(det.get("T") == normalize_team(T)) if det.get("T") else None,
                                 **{k: v for k, v in det.items() if k in ("from_", "geo", "n_a24", "n_a48")}))
    pend[batch] = rows
out["pending_batches"] = pend

# 八、不认 + 没处可借里，今年竞彩卖过的（近似：2026 年这组有一场，同赛事 15 分钟内有一场没接上的竞彩比赛）
jc_by_lg = defaultdict(list)
for mid, m in M.items():
    if m["src"] == "jc" and m["kos"] >= "2026" and not claimed[mid]:
        jc_by_lg[m["lg"]].append(m["ko"])
left = defaultdict(set); sold = defaultdict(set)
for r in res:
    if r["cls"].startswith(("①", "②过了", "B 已有")):
        continue
    lab = "没处可借" if r["cls"] == "没处可借" else "不认"
    left[lab].add((r["src"], r["key"]))
    for mid in groups[r["src"], r["key"], r["lg"]]:
        m = M[mid]
        if m["kos"] >= "2026" and any(abs(x - m["ko"]) <= 900 for x in jc_by_lg.get(m["lg"], ())):
            sold[lab].add((r["src"], r["key"]))
out["left_for_owner"] = {k: dict(identities=len(v), jc_2026_proxy=len(sold[k])) for k, v in left.items()}
out["seconds"] = round(time.monotonic() - t0, 1)
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
print(json.dumps({k: out[k] for k in ("inventory", "groups_by_class", "identities_by_class", "leave_one_out", "threshold_pairs", "left_for_owner", "seconds")}, ensure_ascii=False, indent=1))
