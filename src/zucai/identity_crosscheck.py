"""Read-only team checks shared by the daily audit and the offline health report."""

import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from zucai.identity_provider_audit import check_provider
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.base import _atomic_write
from zucai.sources.fd_ingest import _canonical

FILE = "state/audit/apif_identity_crosscheck.csv"
REGISTRY = Path(__file__).resolve().parents[2] / "data/identity_reviews/t237-identity-checks.json"
KINDS = (
    "跨国或跨洲",
    "正式球队绑多个编号",
    "相隔不到48小时",
    "同场重复",
    "同国同名不同号",
    "三小时内对手不同",
    "别的来源有而接口没有",
    "在用对照对不上",
    "只有一队相同",
    "索引指向别队",
)
HOUR = 3600


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _decided():
    if not REGISTRY.exists():
        return set()
    data = json.loads(REGISTRY.read_bytes())
    if (
        not isinstance(data, dict)
        or data.get("version") != 1
        or not isinstance(data.get("decisions"), list)
    ):
        raise ValueError("球队反查登记格式无效")
    seen = set()
    for row in data["decisions"]:
        if (
            not isinstance(row, dict)
            or row.get("status") != "approved"
            or row.get("approved_by") != "qw5563680"
            or row.get("kind") not in KINDS
            or not isinstance(row.get("key"), list)
            or not row["key"]
            or row.get("decision") not in ("是", "不是", "同一家、换过号、不并")
            or not isinstance(row.get("reason"), str)
            or not row["reason"].strip()
            or not isinstance(row.get("evidence"), list)
            or not row["evidence"]
            or any(
                not isinstance(proof, dict)
                or not isinstance(proof.get("kind"), str)
                or not proof["kind"].strip()
                for proof in row["evidence"]
            )
        ):
            raise ValueError("球队反查须有完整的所有者批准记录和证据")
        validate_approvals({"checks": {"1": row}}, require_metadata=True)
        case = row["kind"], _encode(row["key"])
        if case in seen:
            raise ValueError("球队反查重复登记")
        seen.add(case)
    return seen


class _Game(NamedTuple):
    mid: str
    source: str
    league: str
    home: int
    away: int
    kickoff: str
    status: str
    time: float

    def evidence(self, names):
        return [self.mid, self.league, self.kickoff, names[self.home], names[self.away]]


def _split_groups(games, state):
    groups = defaultdict(set)
    for g in games:
        for t in (g.home, g.away):
            if t in state.split:
                groups[g.league, state.split[t]].add(g.mid)
    decisions = state.clubs.decisions.copy()
    decisions.update(((r["league"], r["provider_team_id"]), r) for r in state.clubs.review_rows())
    classes = dict.fromkeys(("程序自己认待并", "规矩挡着", "要人看", "登记了排除"), 0)
    blocked, manual = Counter(), Counter()
    for key, mids in groups.items():
        row = decisions.get(key, {})
        section, reason = row.get("section"), row.get("reason", "未判明")
        if mids.issubset(state.excluded):
            classes["登记了排除"] += 1
        elif (
            section in ("previous", "automatic")
            or not row
            and _canonical(state.clubs.aliases, *key)
        ):
            classes["程序自己认待并"] += 1
        elif section == "rejected" or reason.endswith("目标赛事未登记国家或足联"):
            # Worldwide competitions have no country to compare: they wait for an approved list.
            classes["规矩挡着"] += 1
            why = "国别不符" if reason.startswith("国别不符") else "类别"
            blocked[why if section == "rejected" else "全球性赛事"] += 1
        else:
            classes["要人看"] += 1
            manual["撞车" if section in ("collision", "late_clash") else reason.split("，")[0]] += 1
    return dict(total=len(groups), classes=classes, blocked=blocked, manual=manual)


def _nearby(by_team, seconds):
    for team, games in by_team.items():
        games.sort(key=lambda g: (g.time, g.mid))
        for i, first in enumerate(games):
            for j in range(i + 1, len(games)):
                second = games[j]
                gap = second.time - first.time
                if gap > seconds:
                    break
                yield team, first, second, gap


def _close_games(games, state, results, links, names, report):
    # The raw ids determine duplicate and opponent checks. Only rest combines split ids.
    raw, finished = defaultdict(list), defaultdict(list)
    eq = state.clubs.equivalent

    def sides(game):
        return {eq.get(t, t) for t in (game.home, game.away)}

    for g in games:
        if g.status != "cancelled":
            for t in {g.home, g.away}:
                raw[t].append(g)
        if g.status == "finished" and g.mid in results and g.mid not in state.excluded:
            for t in sides(g):
                finished[t].append(g)
    opponents = defaultdict(list)
    for t, a, b, _ in _nearby(raw, 3 * HOUR):
        first = a.away if t == a.home else a.home
        second = b.away if t == b.home else b.home
        if first == second:
            if a.source == b.source and t <= first:
                report("同场重复", sorted([a.mid, b.mid]), [a.evidence(names), b.evidence(names)])
        elif a.mid not in state.excluded and b.mid not in state.excluded:
            opponents[tuple(sorted((first, second)))].append(
                [names[t], a.evidence(names), b.evidence(names)]
            )
    for pair, evidence in opponents.items():
        report("三小时内对手不同", pair, sorted(evidence))

    totals = dict(friendly=0, under40=0, friendly40=0)
    for t, a, b, gap in _nearby(finished, 48 * HOUR):
        if gap >= 48 * HOUR or (a.mid, b.mid) in links or (b.mid, a.mid) in links:
            continue
        different = a.source != b.source
        if (different and gap <= 3 * HOUR) or (
            sides(a) == sides(b) and gap <= (36 if different else 3) * HOUR
        ):
            continue
        friendly = a.league == b.league == "国际友谊赛"
        if report(
            "相隔不到48小时",
            [t, *sorted([a.mid, b.mid])],
            None if friendly else [names[t], a.evidence(names), b.evidence(names)],
        ):
            totals["friendly"] += friendly
            totals["under40"] += gap < 40 * HOUR
            totals["friendly40"] += friendly and gap < 40 * HOUR
    return totals


def _missing_teams(games, names, report):
    providers = defaultdict(set)
    others = defaultdict(list)
    for g in games:
        for t in (g.home, g.away):
            if g.source == "apif":
                providers[g.league].add(t)
            else:
                others[g.league, g.source, t].append(g.mid)
    for (league, source, t), mids in others.items():
        if league in providers and t not in providers[league]:
            report(
                "别的来源有而接口没有",
                [league, source, t],
                dict(team=names[t], matches=sorted(mids)),
            )


def inspect(db, database, state):
    decided = _decided()
    counts = dict.fromkeys(KINDS, 0)
    rows = []

    def report(kind, key, evidence):
        case = _encode(key)
        if (kind, case) in decided:
            return False
        counts[kind] += 1
        if evidence is not None:
            rows.append(dict(kind=kind, key=case, evidence=_encode(evidence)))
        return True

    names = dict(db.execute("SELECT id,name FROM teams"))
    games = {}
    links = set(db.execute("SELECT provider_match_id,counterpart_id FROM result_source_links"))
    for mid, src, league, h, a, ko, status, link in db.execute("""
        SELECT match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id
        FROM matches"""):
        games[mid] = _Game(
            mid, src, league, h, a, ko, status, datetime.fromisoformat(ko).timestamp()
        )
        if link:
            links.add((mid, link))
    results = {mid for (mid,) in db.execute("SELECT match_id FROM results")}
    summary = dict(pending=counts, split_groups=_split_groups(games.values(), state))
    summary.update(_close_games(games.values(), state, results, links, names, report))
    _missing_teams(games.values(), names, report)
    summary.update(check_provider(db, database, state, games, names, report))
    rows.sort(key=lambda r: (r["kind"], r["key"]))
    return summary, rows


def write_checks(database, rows, today):
    path = Path(database).parent / FILE
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("球队反查清单不允许符号链接")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=("day", "kind", "key", "evidence"), lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(day=today.isoformat(), **r) for r in rows)
    content = buf.getvalue().encode("utf-8")
    if not path.exists() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, content)
