"""Read-only SFC history matching. Only the scoreboard writes supplementary scores."""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from zucai import sfc_draws as draws
from zucai.sfc_club_names import REVIEW
from zucai.sources.football_data import CONFIG_ROOT

PATH = CONFIG_ROOT / "team_aliases/sfc_history.json"
FILE = "draws-half.jsonl"
UNKNOWN = "队名没认出"
CHANGED = "和库里对不上"
INVALID = "记录里没有日期或比分"


def _name(value):
    return "".join((value or "").split())


def _score(value):
    if isinstance(value, str) and (match := re.fullmatch(r"([0-9]+):([0-9]+)", value)):
        return tuple(map(int, match.groups()))


def _day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _evidence(item):
    return (
        isinstance(item, dict)
        and _text(item.get("issue_no"))
        and draws.issue_number(item["issue_no"])
        and type(item.get("seq")) is int
        and 1 <= item["seq"] <= 14
        and item.get("side") in ("home", "away")
        and _day(item.get("date"))
        and _text(item.get("opponent"))
        and _score(item.get("score"))
        and _text(item.get("match_id"))
        and re.fullmatch(r"[^:\s]+:\S+", item["match_id"])
    )


def load(path=None):
    """Validate the whole table before making any history-only mapping available."""

    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("往期开奖队名表有重复字段")
        return fields

    document = json.loads(Path(path or PATH).read_bytes(), object_pairs_hook=unique)
    if (
        not isinstance(document, dict)
        or type(document.get("version")) is not int
        or document["version"] != 1
        or not isinstance(document.get("names"), dict)
    ):
        raise ValueError("往期开奖队名表结构无效")
    names = {}
    for label, entry in document["names"].items():
        if (
            not _name(label)
            or not isinstance(entry, dict)
            or not all(
                _text(entry.get(k)) for k in ("canonical", "status", "approved_by", "approved_utc")
            )
            or not isinstance(entry.get("evidence"), list)
            or not entry["evidence"]
            or not all(map(_evidence, entry["evidence"]))
        ):
            raise ValueError(f"往期开奖队名或证据无效：{label}")
        if entry["status"] != "approved":
            continue
        if (
            entry.get("approved_by") != "qw5563680"
            or datetime.fromisoformat(entry["approved_utc"]).utcoffset() != timedelta(0)
            or not re.fullmatch(REVIEW, str(entry.get("approval_pr", "")))
        ):
            raise ValueError(f"往期开奖队名缺少所有者批准记录：{label}")
        if _name(label) in names:
            raise ValueError(f"往期开奖队名重复：{label}")
        names[_name(label)] = entry["canonical"]
    return names


def _archive_games(root):
    """Project only the same three tables as the scoreboard, without a second restore."""
    from zucai.cloud_feeds import TABLES
    from zucai.forecast_archive import _path

    feed = json.loads(_path(root, "feed_manifest.json").read_bytes())
    if feed["version"] not in (1, 2):
        raise ValueError("不支持的云端归档版本")

    def rows(table, *fields):
        key = f"state/{table}.jsonl"
        raw = _path(root, key).read_bytes()
        if draws._sha(raw) != feed["files"][key]:
            raise ValueError(f"往期开奖核对归档校验失败：{key}")
        legacy = tuple(c for c in TABLES[table] if c != "counterpart_id")
        columns = tuple(feed.get("columns", {}).get(table, legacy))
        lines = raw.splitlines()
        if columns not in (TABLES[table], legacy) or len(lines) != feed["counts"][table]:
            raise ValueError(f"往期开奖核对字段或行数不符：{key}")
        for line in lines:
            record = dict(zip(columns, json.loads(line), strict=True))
            yield tuple(record[f] for f in fields)

    return _Games(rows)


def _database_games(database):
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:

        def rows(table, *fields):
            return db.execute(f"SELECT {','.join(fields)} FROM {table}")

        return _Games(rows)


@dataclass(slots=True)
class _Game:
    day: date
    match_id: str
    source: str
    full: tuple[int, int] | None
    half: tuple[int, int] | None
    available: str | None


class _Games:
    def __init__(self, rows):
        approved = load()
        self.names = defaultdict(set)
        self.games = defaultdict(list)
        canonical = {}
        for key, name, aliases in rows("teams", "id", "name", "aliases"):
            canonical[name] = key
            for label in (name, *json.loads(aliases)):
                if label:
                    self.names[_name(label)].add(key)
        self.approved = {
            label: canonical[name] for label, name in approved.items() if name in canonical
        }
        scores = {
            key: ((h, a), (hh, ha) if hh is not None and ha is not None else None, available)
            for key, h, a, hh, ha, available in rows(
                "results",
                "match_id",
                "home_goals",
                "away_goals",
                "ht_home_goals",
                "ht_away_goals",
                "available_utc",
            )
        }
        for key, home, away, kickoff, source, provider in rows(
            "matches",
            "match_id",
            "home_team_id",
            "away_team_id",
            "kickoff_utc",
            "source",
            "result_provider",
        ):
            day = datetime.fromisoformat(kickoff).astimezone(UTC).date()
            self.games[home, away].append(
                _Game(day, key, provider or source, *scores.get(key, (None, None, None)))
            )

    def _teams(self, game, side):
        full = _name(game[side])
        found = self.names[full] | self.names[_name(game[side + "_short"])]
        if not found and full in self.approved:
            found.add(self.approved[full])
        return found

    def match(self, game):
        """Return only agreeing witnesses. Keep failure reasons for the offline report."""
        day, score = _day(game["date"]), _score(game["score"])
        if game["result"] == "*":
            return "取消", [], []
        if not day or not score:
            return INVALID, [], []
        home, away = self._teams(game, "home"), self._teams(game, "away")
        if not home or not away:
            unknown = {
                game[side]
                or (
                    f"（仅简称）{game[side + '_short']}"
                    if game[side + "_short"]
                    else "（未提供队名）"
                )
                for side, ids in (("home", home), ("away", away))
                if not ids
            }
            return UNKNOWN, unknown, []
        nearby = [
            row
            for h in home
            for a in away
            for row in self.games.get((h, a), ())
            if abs((row.day - day).days) <= 1
        ]
        if not nearby:
            return "库里没有这一场", [], []
        same = [r for r in nearby if r.full == score]
        if not same and any(r.full is not None for r in nearby):
            return "全场比分对不上", [], []
        candidates = [r for r in same if r.half is not None]
        scores = {r.half for r in candidates}
        if not scores:
            return "库里有但没有半场比分", [], []
        if len(scores) > 1:
            return "几个来源半场比分不一样", [], []
        h, a = scores.pop()
        if not (0 <= h <= score[0] and 0 <= a <= score[1]):
            return "半场比分比全场大", [], []
        return (
            "",
            [],
            [
                dict(
                    half=f"{h}:{a}",
                    source=r.source,
                    match_id=r.match_id,
                    result_available_utc=r.available,
                )
                for r in candidates
            ],
        )


def _history(data):
    """The collector keeps first observations immutable and appends later ones to audit."""
    saved = {}
    for row in draws._lines(data.folder / FILE):
        key = row["issue_no"], row["seq"]
        if key in saved or not _score(row["half"]):
            raise ValueError(f"补录半场比分重复或无效：{key}")
        saved[key] = row
    pending = {}
    official = {}
    # Respect the stored worklist. _Archive reconstructs it for pre-index snapshots.
    state = json.loads(data.path.read_bytes()) if data.path.exists() else {}
    work = state.get("half_pending", data.state["half_pending"])
    for issue, seqs in work.items():
        for seq in seqs:
            game = data.rows[issue]["matches"][seq - 1]
            if str(game["seq"]) != str(seq):
                raise ValueError(f"往期开奖场序不符：{issue}/{seq}")
            if game["half"] is None and game["score"] != "*":
                pending[issue, seq] = game
    for issue, seq in saved:
        game = data.rows[issue]["matches"][seq - 1]
        if _score(game["half"]):
            official[issue, seq] = game["half"]
    for audit in draws._lines(data.folder / "draws-audit.jsonl"):
        issue = audit["issue_no"]
        changes = audit["changes"].get("matches", {})
        for game in changes.get("new") or []:
            if _score(game["half"]) and str(game["seq"]).isdigit():
                key = issue, int(game["seq"])
                if key in pending:
                    official[key] = game["half"]
    for key in official:
        pending.pop(key, None)
    return pending, saved, official


def fill(archive, database, *, now=None):
    """Fill new slots without overwriting existing scores or their provenance."""
    if not (Path(archive) / "sfc/draws-state.json").is_file():
        return
    data = draws._Archive(archive)
    pending, saved, _ = _history(data)
    missing = pending.keys() - saved.keys()
    if missing:
        games = _database_games(database)
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
        for issue, seq in missing:
            _, _, choices = games.match(pending[issue, seq])
            if choices:
                witness = min(choices, key=lambda r: r["match_id"])
                saved[issue, seq] = dict(issue_no=issue, seq=seq, **witness, filled_at_utc=stamp)
    draws._write(data.folder / FILE, "".join(draws._dump(saved[k]) for k in sorted(saved)))


def _counts(rows, years, label=None, unknown=None):
    def group(keys):
        result = {"期数": len({key[0] for key in keys}), "场数": len(keys)}
        if label:
            result[label] = dict(sorted(Counter(rows[k] for k in keys).items()))
        if unknown is not None:
            names = Counter(name for key in keys for name in unknown.get(key, ()))
            result[UNKNOWN] = dict(sorted(names.items()))
        return result

    by_year = {year: [] for year in years}
    for key in rows:
        by_year[draws._year(key[0])].append(key)
    return {**group(rows), "各年": {year: group(keys) for year, keys in by_year.items()}}


def summary(data, database=None):
    """Recheck receipts against the current snapshot without adding or changing any."""
    pending, saved, official = _history(data)
    games = None
    if database is not None:
        games = _database_games(database)
    elif (data.folder.parent / "feed_manifest.json").is_file():
        games = _archive_games(data.folder.parent)
    sources, reasons, details = {}, {}, {}
    unknown = {}
    changed = []
    provenance_changes = []
    for key, game in sorted(pending.items()):
        old = saved.get(key)
        if games is None:
            if old:
                sources[key] = old["source"]
                continue
            reason = "缺少比赛库，尚未核对"
        else:
            reason, names, choices = games.match(game)
            if old:
                # match() only returns candidates that agree on the half-time score.
                if choices and choices[0]["half"] == old["half"]:
                    sources[key] = old["source"]
                    if not any(
                        row["match_id"] == old["match_id"] and row["source"] == old["source"]
                        for row in choices
                    ):
                        provenance_changes.append({"saved": old, "current": choices})
                    continue
                changed.append({**old, "current": choices, "reason": reason or "半场比分变化"})
                reason = CHANGED
            elif names:
                unknown[key] = names
        reason = reason or "可补，待记分板写入"
        reasons[key] = reason
        issue, seq = key
        details.setdefault(reason, {}).setdefault(issue, []).append(seq)
    years = sorted({draws._year(issue) for issue, _ in pending})
    return {
        "官方没给": _counts(pending, years),
        "已补": _counts(sources, years, "各来源"),
        "还差": {**_counts(reasons, years, "原因", unknown), "逐场": details},
        "官方后来给了": len(official),
        "比赛编号或来源变化": provenance_changes,
        CHANGED: changed,
        "与官方不同": [
            {**saved[k], "official": v}
            for k, v in sorted(official.items())
            if k in saved and _score(v) != _score(saved[k]["half"])
        ],
    }
