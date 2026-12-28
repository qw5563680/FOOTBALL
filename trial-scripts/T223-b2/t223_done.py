"""T223 合并后验收（单子第 175–179 行、补正一第 239 行）：重新排队的那些问完没有，问回来是什么。
只读，直接从 git 里读数据分支的审计，不落盘。用法：t223_done.py <仓库> <合并前的数据提交> <现在的数据提交> <输出 json>"""
import collections, csv, io, itertools, json, subprocess, sys

csv.field_size_limit(10**9)
repo, before, after, out = sys.argv[1:5]
EP = ("statistics", "events", "lineups", "players")
THREE = {"负分钟", "球员编号重复", "事件没有类型"}
LIST13 = [("events", x) for x in "1551823 1551896 1551910 1561432 1576441 1576483 1576495 1576497 1576505 1576507 1588884 1638198".split()] + [("players", "1630392")]


def short(d):
    for a, b in (("事件时间须为非负", "负分钟"), ("阵容或球员重复", "球员编号重复"), ("事件 type 缺失", "事件没有类型"),
                 ("端点球队 ID 不属于", "球队编号不是主客"), ("阵容名单字段缺失", "首发空壳"), ("供应商 ID 须为正整数", "球员没编号（老规矩）")):
        if d.startswith(a):
            return b
    return "别的:" + d[:24]


def names(sha):
    text = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", sha, "state/audit/"], check=True, capture_output=True, text=True).stdout.split("\n")
    shards = sorted(n for n in text if n.startswith("state/audit/stats_ingest_audit/") and n.endswith(".csv"))
    return ["state/audit/stats_ingest_audit.csv", *shards]


def rows(sha):
    for name in names(sha):
        p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:{name}"], stdout=subprocess.PIPE)
        yield from csv.DictReader(io.TextIOWrapper(p.stdout, encoding="utf-8", newline=""))
        assert p.wait() == 0, name


def load(sha):
    """每场每样最后一张回执（副本也算，和程序 saved_endpoint_observations 一样按先后定）。"""
    latest, why, count, kept = {}, collections.defaultdict(lambda: collections.defaultdict(set)), 0, []
    for n, row in enumerate(rows(sha)):
        count = n + 1
        ep = row["endpoint"]
        if ep not in EP or row["outcome"] not in ("rejected", "ingested"):
            continue
        key, stamp = (ep, row["provider_fixture_id"]), row["captured_utc"]
        if row["outcome"] == "rejected" and row["reason"] == "解析拒绝":
            why[key][stamp].add(short(row["detail"]))
            kept.append((n, "row", key, short(row["detail"]), stamp, row["league"], row["season"], row["raw_sha256"], 0, "", row["reason"]))
            continue
        detail = {} if row["outcome"] == "rejected" else json.loads(row["detail"])
        state = "整份被挡" if row["outcome"] == "rejected" else "有行被挡" if detail.get("rejected") else "跳过几个收下" if row["record_key"].startswith("partial:") else "收下"
        if key not in latest or stamp >= latest[key][0]:
            latest[key] = (stamp, state, short(row["detail"]) if state == "整份被挡" else "", row["record_key"][:8], bool(detail.get("valid_keys")), row["reason"])
        kept.append((n, state, key, short(row["detail"]) if state == "整份被挡" else "", stamp, row["league"], row["season"], row["raw_sha256"], detail.get("inserted") or 0, row["record_key"][:8], row["reason"]))
    return latest, why, count, kept


old, old_why, n_old, _ = load(before)
new, new_why, n_new, kept = load(after)
print("审计行数", n_old, "→", n_new, "；四样有回执的", len(old), "→", len(new))


def reasons(latest, why, key):
    stamp, state, whole = latest[key][:3]
    return {whole} if state == "整份被挡" else why[key].get(stamp, {"?"}) if state == "有行被挡" else set()


table = lambda latest, why: collections.Counter((k[0], latest[k][1], "/".join(sorted(reasons(latest, why, k)))) for k in latest if latest[k][1] in ("整份被挡", "有行被挡"))
print("\n合并前最后一张被挡的："); [print(" ", v, *k) for k, v in sorted(table(old, old_why).items(), key=lambda x: -x[1])]
print("\n现在最后一张被挡的："); [print(" ", v, *k) for k, v in sorted(table(new, new_why).items(), key=lambda x: -x[1])]
queue = {k for k in old if old[k][1] in ("整份被挡", "有行被挡") and reasons(old, old_why, k) & THREE} | set(LIST13)
print("\n本单三样（加补正一那 13 样）：", len(queue), "样", len({f for _, f in queue}), "场；现在：", dict(collections.Counter((k[0], new[k][1]) for k in queue)))
left = sorted(k for k in queue if new[k][1] in ("整份被挡", "有行被挡"))
print("还挡着的", [(k, new[k][:3], sorted(reasons(new, new_why, k))) for k in left][:20])
fresh = [r for r in kept if r[0] >= n_old]
print("\n合并以后新记的「整份被挡」「有行被挡」，按原因：", dict(collections.Counter((r[2][0], r[1], r[3]) for r in fresh if r[1] in ("row", "整份被挡"))))
print("合并以后新出现的 负分钟／重复／没类型：", sum(1 for r in fresh if r[3] in THREE))
mine = [r for r in fresh if r[2] in queue and r[1] in ("收下", "跳过几个收下")]
print("\n这些样合并以后收下的回执", len(mine), "张，用到的原件（一份＝一次请求）", len({r[7] for r in mine}), "；最早", min(r[4] for r in mine), "最晚", max(r[4] for r in mine))
by = collections.defaultdict(lambda: [set(), 0])
for r in mine:
    by[(r[2][0], r[5], r[6])][0].add(r[2][1]); by[(r[2][0], r[5], r[6])][1] += r[8]
tot = collections.defaultdict(lambda: [0, 0])
for (ep, lg, se), (fx, ins) in by.items():
    tot[ep][0] += len(fx); tot[ep][1] += ins
print("各样 场数、新存行数", {k: tuple(v) for k, v in tot.items()})
print("\n补正一那 13 样：")
for k in LIST13:
    print(" ", k, "合并前", old.get(k, ("-",))[:3], "现在", new[k][:5], "收下的回执", sum(1 for r in mine if r[2] == k))
json.dump({"by": [[*k, len(v[0]), v[1]] for k, v in sorted(by.items())], "left": [list(k) for k in left], "queue": sorted(map(list, queue))}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
