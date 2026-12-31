"""队名大单接上以后，再把 241 个国内赛事的老比赛加进去，正式模型和新模型里面那一层报得准不准。每月 1 号截一次、猜当月，只用 2025-08 以前。
库只读：把临时编号换成正式球队，只在内存里的临时表上换，库一个字不写。
用法：real_241.py <库> <装好名单的 api_football.json> <装好名单的 football_data_co_uk.json> <起月> <止月> <出口.pkl> <rows241.json> <league_map.json>"""
import json, pickle, re, sqlite3, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.predict.derive import crs, had
from zucai.predict.goal_pricing import model as B
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _score_label
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, aliases, fd, first, last, out, games, registry = sys.argv[1:9]; assert last < "2025-08"; t0 = time.time(); say = lambda *a: print(*a, flush=True)
NUM = re.compile(r"(?:t209:)?apif:(?:[^:]+:)?team:(\d+)$"); path = Path(db).resolve(strict=True); uri = path.as_uri() + "?mode=ro&immutable=1"
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
name = {}
for entries in read(aliases).values():
    if isinstance(entries, dict):
        for number, e in entries.items():
            if isinstance(e, dict) and e.get("canonical") and e.get("status") != "proposed": name.setdefault(int(number), e["canonical"])
old = defaultdict(set)
for entries in read(fd).values():
    if isinstance(entries, dict):
        for english, e in entries.items():
            if isinstance(e, dict) and e.get("canonical") and e["canonical"] != english: old[e["canonical"]].add(english)
c = sqlite3.connect(uri, uri=True); teams = c.execute("select id,name,aliases from teams").fetchall(); by_name = {n: i for i, n, _ in teams}; used = Counter()
for h, a in c.execute("select home_team_id,away_team_id from matches"): used[h] += 1; used[a] += 1
owners = defaultdict(set)
for i, n, al in teams:
    for label in [n, *json.loads(al or "[]")]:
        if m := NUM.match(label): owners[int(m[1])].add(i)
move, why = {}, Counter()
for number, chinese in name.items():
    ids = owners.get(number, set()); target = by_name.get(chinese) or next((by_name[e] for e in sorted(old[chinese]) if e in by_name), None)
    if target is None:
        if not ids: why["库里没有"] += 1; continue
        target = min(ids); why["没有正式队，自己几行并一行" if len(ids) > 1 else "没有正式队，不动"] += 1
    else: why["并进正式队"] += 1
    for i in ids - {target}: move[i] = target
# 改名那几家：英文名一行、中文名一行都在库里的，并成一行
for chinese, english in old.items():
    for e in english:
        if e in by_name and chinese in by_name and by_name[e] != by_name[chinese]: move[by_name[e]] = by_name[chinese]; why["中英两行并一行"] += 1
for i in list(move):
    while move[i] in move: move[i] = move[move[i]]
say("编号", dict(why), "要挪的临时队", len(move), "牵动比赛", sum(used[i] for i in move))
# 241 个赛事踢完的比赛：编号照名单认队，没名字的用库里那一行，库里也没有的新建一行；同两支队 48 小时以内已经有的不加
from datetime import datetime, timedelta, timezone
label = {int(k): v["config"]["league"] for k, v in read(registry)["providers"]["apif"].items() if isinstance(v, dict) and v.get("history_only")}; assert len(label) == 241, len(label)
go = lambda i: move.get(i, i); own = {n: go(max(ids, key=lambda i: (used[i], -i))) for n, ids in owners.items()}
for number, chinese in name.items():
    if number not in own and chinese in by_name: own[number] = go(by_name[chinese])
pairs = defaultdict(list)
for h, a, k in c.execute("select home_team_id,away_team_id,kickoff_utc from matches"): pairs[frozenset((go(h), go(a)))].append(datetime.fromisoformat(k.replace("Z", "+00:00")))
top = max(i for i, *_ in teams); new, more_m, more_r, skipped = {}, [], [], 0; STAMP = "%Y-%m-%dT%H:%M:%S.000000Z"
for f, lg, k, hn, an, hg, ag in read(games):
    if lg not in label or k >= "2025-08": continue
    at = datetime.fromisoformat(k).astimezone(timezone.utc)
    for n in (hn, an):
        if n not in own: top += 1; own[n] = top; new[n] = top
    pair = frozenset((own[hn], own[an]))
    if len(pair) < 2 or any(abs(x - at) < timedelta(hours=48) for x in pairs[pair]): skipped += 1; continue
    pairs[pair].append(at); more_m.append((f"apif:{f}", "apif", label[lg], own[hn], own[an], at.strftime(STAMP), None, "finished", None, "apif", None)); more_r.append((f"apif:{f}", hg, ag, None, None, (at + timedelta(hours=3)).strftime(STAMP), "assumed"))
old_ids = {r[0] for r in c.execute("select match_id from matches")}; keep = [i for i, r in enumerate(more_m) if r[0] not in old_ids]; skipped += len(more_m) - len(keep); more_m = [more_m[i] for i in keep]; more_r = [more_r[i] for i in keep]
say("国内赛事加", len(more_m), "场，跳过", skipped, "新队", len(new)); c.close()


def corpus(mapping, extra=False):
    def connect():
        c = sqlite3.connect(uri, uri=True)
        if mapping:
            c.execute("pragma temp_store=memory"); c.execute("create temp table matches as select * from main.matches"); c.execute("create index temp.i_h on matches(home_team_id)"); c.execute("create index temp.i_a on matches(away_team_id)")
            for side in ("home", "away"): c.executemany(f"update temp.matches set {side}_team_id=? where {side}_team_id=?", [(new, i) for i, new in mapping.items()])
            c.execute("delete from temp.matches where home_team_id=away_team_id"); c.execute("create index temp.i_m on matches(match_id)")
            if extra:
                c.executemany(f"insert into temp.matches values ({','.join('?' * 11)})", more_m)
                for table, rows in (("results", more_r), ("teams", [(i, f"apif:team:{n}", "[]") for n, i in new.items()])):
                    c.execute(f"create temp table {table} as select * from main.{table}"); c.executemany(f"insert into temp.{table} values ({','.join('?' * len(rows[0]))})", rows)
                c.execute("create index temp.i_r on results(match_id)"); c.execute("create unique index temp.i_t on teams(id)"); c.execute("analyze temp")
            c.commit()
        return c
    engine = create_engine("sqlite+pysqlite://", creator=connect)
    with Session(engine) as session: return HistoryCorpus(session, with_absences=False, absence_root=path.parent, date_late=True)


end_all = pd.Timestamp("2025-08-01T00:00Z"); H = {}
for world, extra in (("没加", False), ("加上", True)):
    H[world] = full_history(corpus(move, extra), end_all, neutral_venues=NeutralVenues.read(), captured_training_only=False); say("读", world, len(H[world]), "场", round(time.time() - t0), "秒")
base = read_version_parameters("t164-pre").parameters
ways = {"正式": B.read_parameters(read(Path(B.__file__).parents[4] / "data/model/goal_pricing.json")["parameters"]), "新模型里层": B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, season_discount=1.0, coach_discount=1.0)}; say({k: str(v)[:160] for k, v in ways.items()})
LF = {(h, a): _score_label(h, a) for h in range(25) for a in range(25)}
def price(l, level, m, h, a):
    g = B.score_matrix(*np.exp(l), league_mean=np.exp(level), dispersion=m.dispersion, rho=m.rho); w = had(g); y = "h" if h > a else "d" if h == a else "a"
    return -np.log(max(w[y], 1e-15)), -np.log(max(crs(g)[LF[h, a]], 1e-15)), max(w, key=w.get) == y, w["h"], w["d"], w["a"]
info, res = [], {(k, w): [] for k in ways for w in H}; clock = Counter()
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); past = {w: [r for r in rows if r["available_utc"] < at] for w, rows in H.items()}; todo = {w: {r["match_id"]: r for r in rows if at <= r["kickoff_utc"] < end} for w, rows in H.items()}
    ids = [i for i in todo["没加"] if i in todo["加上"]]; seen = {w: Counter(t for r in past[w] for t in (r["home_id"], r["away_id"])) for w in H}
    for i in ids:
        r, s = todo["没加"][i], todo["加上"][i]
        info.append((i, r["league"], pd.Timestamp(r["kickoff_utc"]).strftime("%Y-%m-%d"), r["home_id"], r["away_id"], s["home_id"], s["away_id"], seen["没加"][r["home_id"]], seen["没加"][r["away_id"]], seen["加上"][s["home_id"]], seen["加上"][s["away_id"]], int(r["home_goals"]), int(r["away_goals"])))
    for w in H:
        data = B.prepare(past[w], at)
        for k, p in ways.items():
            t = time.time(); m = B.fit(data, at, p); clock[k, w] += time.time() - t
            for i in ids:
                r = todo[w][i]; level, _, _, l = _current_baseline(m, r); res[k, w].append(price(l, level, m, int(r["home_goals"]), int(r["away_goals"])))
    say(at.date(), {w: len(v) for w, v in past.items()}, "考", len(ids), "只在一边", len(todo["没加"]) - len(ids), len(todo["加上"]) - len(ids), {f"{k}{w}": round(v) for (k, w), v in clock.items()}, round(time.time() - t0), "秒")
names = {i: n for i, n, _ in teams}
pickle.dump((info, {k: np.array(v, float) for k, v in res.items()}, names, move), open(out, "wb")); say("完", round(time.time() - t0))
