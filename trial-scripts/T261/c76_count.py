"""数「加时的球算进了 90 分钟比分」的比赛。只读，不联网。

用法：python -I c76_count.py --db 库.db --manifest stats_rows_manifest.json \
        --rows 技术包目录 [--rows ...] --pages 原件目录或zip [--pages ...] --out 结果.txt
--pages 收整季页、每日页、逐场批量页（带 response 的 fixtures 原件），同一场取采得最晚的一份；
页里自己带着进球事件的（照编号问回来的就是），也拿来数。
"""

import argparse
import io
import json
import re
import sqlite3
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import zstandard

NONE = (None, None)
DONE = {"FT", "AET", "PEN"}
NOT_KNOCKOUT = re.compile(r"Group|League (Stage|Phase)|Regular Season|Apertura|Clausura", re.I)
TWO_LEGS = re.compile(r"Semi|2nd Leg|Play-?offs|Relegation", re.I)
# 两回合 3:1，不用踢加时，接口标错了状态，90 分钟栏是对的。
STATUS_ONLY = {253432}


def pair(value):
    value = value or {}
    return value.get("home"), value.get("away")


def page_goals(row):
    """原件里的事件换成技术包那种写法，数一遍。"""
    home = row["teams"]["home"]["id"]
    return count(
        dict(
            event_type=item["type"],
            detail=item["detail"],
            side="home" if item["team"]["id"] == home else "away",
            elapsed=item["time"]["elapsed"],
            raw_value=item.get("comments"),
        )
        for item in row["events"]
    )


def add_page(raw, stamp, games, goals):
    try:
        rows = json.loads(raw).get("response") or []
    except (ValueError, AttributeError):
        return
    for row in rows:
        fixture = row.get("fixture") if isinstance(row, dict) else None
        if not fixture or "score" not in row:
            continue
        if row.get("events"):
            goals[fixture["id"]].add(page_goals(row))
        old = games.get(fixture["id"])
        if old and old["stamp"] >= stamp:
            continue
        score, league = row["score"], row["league"]
        games[fixture["id"]] = dict(
            stamp=stamp,
            status=fixture["status"]["short"],
            league=league["id"],
            season=league["season"],
            round=league.get("round") or "",
            day=fixture["date"][:10],
            total=pair(row["goals"]),
            half=pair(score.get("halftime")),
            ninety=pair(score.get("fulltime")),
            extra=pair(score.get("extratime")),
        )


def read_pages(paths):
    games, goals = {}, defaultdict(set)
    for path in map(Path, paths):
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for file in files:
            if file.suffix == ".zip":
                with zipfile.ZipFile(file) as archive:
                    for item in archive.infolist():
                        name = item.filename
                        if name.endswith(".json") and not name.endswith(".meta.json"):
                            stamp = "/".join(name.split("/")[-2:])
                            add_page(archive.read(item), stamp, games, goals)
            elif file.suffix == ".json" and not file.name.endswith(".meta.json"):
                add_page(file.read_bytes(), f"{file.parent.name}/{file.name}", games, goals)
    return games, goals


def read_goals(manifest, folders):
    events = defaultdict(list)
    for shard in json.loads(Path(manifest).read_bytes())["row_shards"]:
        path = next(p for f in folders if (p := Path(f) / shard["name"]).is_file())
        with path.open("rb") as raw:
            stream = zstandard.ZstdDecompressor().stream_reader(raw)
            for line in io.TextIOWrapper(stream, encoding="utf-8"):
                if '"match_events"' not in line[:60]:
                    continue
                item = json.loads(line)
                row = dict(zip(item["columns"], item["row"], strict=True))
                events[int(row["provider_fixture_id"])].append(row)
    return events


def count(rows):
    """90 分钟以内的主、客进球，以后的主、客进球；点球大战不算。"""
    out = [0, 0, 0, 0]
    for row in rows:
        if (
            row["event_type"] == "Goal"
            and row["detail"] in {"Normal Goal", "Own Goal", "Penalty"}
            and "Penalty Shootout" not in (row["raw_value"] or "")
        ):
            out[(row["side"] != "home") + 2 * ((row["elapsed"] or 0) > 90)] += 1
    return tuple(out)


def readings(rows):
    """接口改过的场次有几份事件：每条记录的最新一份、最后采到的一页、每一页各数一遍。"""
    latest = {}
    for row in rows:
        old = latest.get(row["record_key"])
        key = (row["version"] or 0, row["captured_utc"])
        if old is None or key > (old["version"] or 0, old["captured_utc"]):
            latest[row["record_key"]] = row
    pages = defaultdict(list)
    for row in rows:
        pages[row["raw_sha256"]].append(row)
    last = max(rows, key=lambda row: row["captured_utc"])["raw_sha256"]
    return [count(latest.values()), count(pages[last]), *map(count, pages.values())]


def check(number, game, seen, friendly):
    """(哪一种, 应该的 90 分钟比分或 None, 凭什么)；没毛病返回 None。"""
    total, ninety, extra = game["total"], game["ninety"], game["extra"]
    full = [r for r in seen if (r[0] + r[2], r[1] + r[3]) == total]
    has_extra = extra != NONE and sum(x or 0 for x in extra) > 0
    if ninety[0] > total[0] or ninety[1] > total[1]:
        fits = any(r[:2] == total and (r[0] + r[2], r[1] + r[3]) == ninety for r in seen)
        return "丙", total if fits else None, "进球事件"
    if game["status"] == "FT" and has_extra:
        right = (total[0] - (extra[0] or 0), total[1] - (extra[1] or 0))
        return ("乙", right, "总比分减加时栏") if ninety == total and min(right) >= 0 else None
    if game["status"] == "FT":
        if full and not friendly and all(r[:2] != ninety for r in full):
            return "丁", full[0][:2], "进球事件"
        return None
    if game["status"] != "AET" or total != ninety or number in STATUS_ONLY:
        return None
    kind = "庚" if total[0] == total[1] else "甲"
    if full:
        same = any(r[:2] == ninety for r in full)
        return None if same else (kind, full[0][:2], "进球事件")
    if kind == "庚":
        return None if total == (0, 0) else ("庚？", None, "没有完整事件")
    right = (total[0] - (extra[0] or 0), total[1] - (extra[1] or 0))
    if has_extra and right[0] == right[1] >= 0:
        return kind, right, "总比分减加时栏"
    if min(total) == 0 and not TWO_LEGS.search(game["round"]):
        return kind, (0, 0), "一场定胜负、有一边没进球"
    return kind, None, "没有完整事件"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--rows", action="append", required=True)
    parser.add_argument("--pages", action="append", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    db = sqlite3.connect(Path(args.db).resolve().as_uri() + "?mode=ro", uri=True)
    league = dict(db.execute("SELECT match_id, league FROM matches"))
    linked = {
        f"apif:{fixture}": match
        for fixture, match in db.execute(
            "SELECT provider_fixture_id, match_id FROM apif_fixture_index"
            " WHERE match_id IS NOT NULL"
        )
    }
    linked |= dict(db.execute("SELECT provider_match_id, counterpart_id FROM result_source_links"))
    games, asked = read_pages(args.pages)
    goals = read_goals(args.manifest, args.rows)
    found, hidden = defaultdict(list), []
    known = {}
    for number, game in games.items():
        key = f"apif:{number}"
        name = league.get(key) or league.get(linked.get(key))
        if name and game["status"] in DONE and None not in (*game["total"], *game["ninety"]):
            known[number] = name
    knockout = {(g["league"], g["round"]) for g in games.values() if g["status"] in {"AET", "PEN"}}
    for number, name in known.items():
        game, rows = games[number], goals.get(number)
        seen = (readings(rows) if rows else []) + sorted(asked.get(number, ()))
        friendly = name == "国际友谊赛"
        result = check(number, game, seen, friendly)
        if result:
            found[result[0], result[2] if result[1] else "没着落"].append((number, result[1]))
        elif (
            not seen
            and not friendly
            and game["status"] == "FT"
            and game["total"][0] == 0 < game["total"][1]
            and game["total"] == game["ninety"]
            and game["half"] in {(0, 0), NONE}
            and "2020-01" <= game["day"][:7] <= "2025-05"
            and (game["league"], game["round"]) in knockout
            and not NOT_KNOCKOUT.search(game["round"])
        ):
            hidden.append(number)
    lines = [f"有事件的比赛 {len(goals)} 场，看过比分栏的 {len(known)} 场"]
    for (kind, basis), rows in sorted(found.items()):
        text = "；".join(
            f"{n} {games[n]['ninety'][0]}:{games[n]['ninety'][1]}"
            + (f"→{right[0]}:{right[1]}" if right else "")
            for n, right in sorted(rows)
        )
        old = sum(games[n]["season"] < 2023 for n, _ in rows)
        lines.append(f"{kind}｜{basis}（{len(rows)}，其中 2022 赛季以前 {old}）：{text}")
    old = sorted(n for n in hidden if games[n]["season"] < 2023)
    new = sorted(n for n in hidden if games[n]["season"] >= 2023)
    lines.append(f"丁的候选｜2022 赛季以前（{len(old)}）：" + "、".join(map(str, old)))
    lines.append(f"丁的候选｜2023 赛季起（{len(new)}）：" + "、".join(map(str, new)))
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(line[:60] for line in lines))
    print(Counter(known.values()).most_common(3))


if __name__ == "__main__":
    main()
