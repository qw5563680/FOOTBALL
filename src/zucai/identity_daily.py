"""Build the daily team list from accepted matches and archived collection evidence.

None of the cross-league comparisons here authorises an identity or a match link.
"""

import csv
import io
from collections import defaultdict

from zucai.digest_display import BEIJING, _day, _instant
from zucai.identity_clubs import CLASHED, LATE
from zucai.identity_cups import ELIMINATED, UNKNOWN_ROUND
from zucai.identity_review import AUTO_FILE, DAILY_FILE, _read
from zucai.league_registry import provider_entries
from zucai.sources.apif_identity_guard import load_exclusions, matching_exclusions
from zucai.sources.base import _atomic_write
from zucai.sources.fd_ingest import _canonical
from zucai.sources.sporttery_aliases import FULL_NAMES

_FIELDS = (
    "provider",
    "league",
    "number",
    "name",
    "kind",
    "first_seen",
    "reason",
    "example",
    "team_id",
    "recognised",
)


# The list keeps the program's own wording in front, so it can still be searched for.
_PLAIN = {
    CLASHED: "两天之内两边都有比赛，同一支队踢不过来",
    LATE: "两天之内两边都有比赛，同一支队踢不过来",
    ELIMINATED: "这个杯赛里输了，后面的轮次又出场",
    UNKNOWN_ROUND: "查不出它是不是已经淘汰",
    "需人工核，洲际来源赛事无法确定俱乐部所属国家": "只在洲际比赛里批过，不知道它是哪国的",
    "需人工核，目标赛事未登记国家或足联": "这个赛事该有哪些国家的队，还没登记",
}


def _rows(path):
    return _read(path) if path.exists() else ()


def _key(row):
    return row["provider"], row["league"], str(row["number"])


def _save(path, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, _FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(sorted(rows, key=_key))
    raw = stream.getvalue().encode()
    if not path.exists() or path.read_bytes() != raw:
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, raw)


def _entry(provider, league, number, name, kind, reason, example, *, first="", team_id=""):
    return dict(
        provider=provider,
        league=league,
        number=str(number),
        name=name,
        kind=kind,
        first_seen=first,
        reason=reason,
        example=example,
        team_id=str(team_id or ""),
    )


def _minute(when):
    return _instant(when).replace(second=0, microsecond=0)


def _jc_index(db):
    result = defaultdict(list)
    for mid, league, home, away, kickoff in db.execute(
        "SELECT match_id,league,home_team_id,away_team_id,kickoff_utc FROM matches "
        "WHERE source='jc' AND status!='cancelled'"
    ):
        for side, tid in enumerate((home, away)):
            result[_minute(kickoff), side, tid].append((mid, league, home, away))
    return result


def _held(root, clubs):
    """Held fixtures are additional evidence, never the only source of new numbers."""
    exclusions = load_exclusions()
    for r in _rows(root / "state/audit/apif_held_unbound.csv"):
        if r["status"] in {"CANC", "ABD", "cancelled"}:
            continue
        league = r["league"]
        mid = "apif:" + r["provider_match_id"]
        ids = (r["home_provider_id"], r["away_provider_id"])
        if any(matching_exclusions(exclusions, league, ids, mid)):
            continue
        for i, pid in enumerate(ids):
            if pid not in clubs.active:
                owners = clubs.owners.get(ids[1 - i], {})
                known = next(iter(owners)) if len(owners) == 1 else None
                yield league, pid, mid, r["kickoff_utc"], i, known, r[("home", "away")[i]]


def _unbound(db, clubs, excluded):
    # ClubIndex.groups deliberately covers only numbers with a known owner.
    temporary = {tid: pid for pid, tid in clubs.temporary.items() if pid not in clubs.active}
    if not temporary:
        return
    for mid, league, ko, home, away in db.execute(
        "SELECT match_id,league,kickoff_utc,home_team_id,away_team_id FROM matches "
        "WHERE source=? AND status!='cancelled'",
        (clubs.provider,),
    ):
        if mid in excluded:
            continue
        for side, tid in enumerate((home, away)):
            if tid in temporary:
                other = (away, home)[side]
                yield league, temporary[tid], mid, ko, side, clubs.equivalent.get(other, other), ""


def _unmatched(db, root, clubs, names, sales, excluded):
    provider = clubs.provider
    raw = {
        (r["league"], r["team_id"]): r
        for r in _rows(root / f"state/audit/{provider}_unmatched_teams.csv")
    }
    approved = defaultdict(set)
    for league, entries in clubs.aliases.items():
        for pid, entry in entries.items():
            if entry.get("name") and _canonical(clubs.aliases, league, pid):
                approved[entry["name"]].add((entry["canonical"], pid))
    history = {
        r["config"]["league"] for r in provider_entries("apif").values() if r.get("history_only")
    }
    groups = defaultdict(dict)
    if provider == "apif":
        for league, pid, mid, ko, side, tid, name in _held(root, clubs):
            groups[league, pid][mid] = (ko, side, tid, name)
    for league, pid, mid, ko, side, tid, name in _unbound(db, clubs, excluded):
        groups[league, pid][mid] = (ko, side, tid, name)
    for (league, pid), games in groups.items():
        data = raw.get((league, pid), {})
        name = (
            data.get("english_name")
            or next((g[3] for g in games.values() if g[3]), "")
            or f"{provider} {pid}"
        )
        reason = "这个编号还没有批过对照"
        for canonical, number in sorted(approved[name]):
            if pid != number:
                reason += f"，名字和{canonical}（接口编号 {number}）一样，编号不一样"
        first = _day(data["first_seen_utc"]).isoformat() if data.get("first_seen_utc") else ""
        examples = []
        team_id = ""
        for mid, (ko, side, tid, _) in sorted(games.items()):
            if tid is None or names[tid].startswith(("apif:", "fdorg:")):
                continue
            candidates = sales.get((_minute(ko), 1 - side, tid), ())
            if len(candidates) != 1:
                continue
            jc, competition, home, away = candidates[0]
            team_id = (home, away)[side]
            name = names[team_id]
            examples.append(
                f"{_day(ko)} {competition} {names[home]} 对 {names[away]}（{jc}、{mid}）"
            )
        kind = "review"
        if not examples and provider == "apif":
            kind = "history" if league in history else "unsold"
        yield _entry(
            provider,
            league,
            pid,
            name,
            kind,
            reason,
            "、".join(examples) or min(games),
            first=first,
            team_id=team_id,
        )


def _fd_unknown(db, root, aliases, names):
    unmatched = {r["normalized"]: r for r in _rows(root / "state/audit/fd_unmatched_teams.csv")}
    if not unmatched:
        return
    seen = set()
    for mid, league, home, away in db.execute(
        "SELECT match_id,league,home_team_id,away_team_id FROM matches "
        "WHERE source='fd' AND status!='cancelled' ORDER BY match_id"
    ):
        for tid in (home, away):
            row = unmatched.get(names[tid])
            if not row or (league, tid) in seen:
                continue
            seen.add((league, tid))
            raw = row["raw_name"]
            if not _canonical(aliases, league, raw):
                yield _entry(
                    "fd",
                    league,
                    raw,
                    raw,
                    "review",
                    "这个英文名还没有对照",
                    mid,
                    first=_day(row["created_utc"]).isoformat(),
                    team_id=tid,
                )


def _shown(db, names, row):
    """The match itself says more than its number does."""
    own = f"{row['provider']}:team:{row['number']}"  # Still without a name in the library.
    games = []
    for mid in row["example"].split("、"):
        game = db.execute(
            "SELECT kickoff_utc,home_team_id,away_team_id FROM matches WHERE match_id=?", (mid,)
        ).fetchone()
        if game is None:
            return row["example"]
        day = _instant(game[0]).astimezone(BEIJING).date()
        home, away = (row["name"] if names[t] == own else names[t] for t in game[1:])
        games.append(f"{day} {home} 对 {away}（{mid}）")
    return "、".join(games)


def _decisions(db, clubs, fd, review):
    for r in review:
        kind = "wait" if r["section"] == "round_unknown" else "review"
        reason = r["reason"]
        example = r["example"]
        if r["section"] == "late_clash":
            pair = r["closest_matches"]
            if any(
                db.execute("SELECT status FROM matches WHERE match_id=?", (mid,)).fetchone()
                != ("finished",)
                for mid in pair
            ):
                kind = "hidden"
            example = "、".join(pair)
        key = r["provider_team_id"]
        yield _entry(
            r["provider"],
            r["league"],
            key,
            r.get("display_name") or r.get("canonical") or key,
            kind,
            reason,
            example,
            first=r["first_seen"],
            team_id=r.get("canonical_team_row_id"),
        )
    for index in clubs:
        for r in (*index.decisions.values(), *index.monitored()):
            if r["section"] != "automatic":
                continue
            pid = r["provider_team_id"]
            origins = [s["league"] for s in r.get("sources", ())] or sorted(
                league for league in index.aliases if _canonical(index.aliases, league, pid)
            )
            yield _automatic(r, origins)
    for r in fd.values():
        if r["section"] == "automatic":
            yield _automatic(r, [s["league"] for s in r["sources"]])


def _automatic(row, origins):
    basis = "英文名" if row["provider"] == "fd" else "编号"
    return _entry(
        row["provider"],
        row["league"],
        row["provider_team_id"],
        row.get("display_name") or row["canonical"],
        "auto",
        f"同一{basis}在{'、'.join(origins)}有生效对照",
        min(m["match_id"] for m in row["matches"]),
        team_id=row["canonical_team_row_id"],
    )


def _lottery(root):
    for r in _rows(root / FULL_NAMES):
        yield _entry(
            "jc-full",
            r["league"],
            r["raw_name"],
            r["canonical"],
            "auto",
            f"竞彩简称{r['raw_name']}，官方全名{r['full_name']}和库里唯一一支有比赛的队相同",
            r["match_id"],
            first=_day(r["captured_utc"]).isoformat(),
            team_id=r["team_id"],
        )


def write_daily(db, root, today, clubs, fd, fd_aliases, review, excluded, previously_known):
    names = dict(db.execute("SELECT id,name FROM teams"))
    sales = _jc_index(db)
    rows = {}
    for index in clubs:
        for row in _unmatched(db, root, index, names, sales, excluded):
            rows[_key(row)] = row
    for row in _fd_unknown(db, root, fd_aliases, names):
        rows[_key(row)] = row
    for row in _decisions(db, clubs, fd, review):
        rows[_key(row)] = row
    for row in _lottery(root):
        rows.setdefault(_key(row), row)

    old = {_key(r): r for r in _rows(root / DAILY_FILE)}
    records = {_key(r): r for r in _rows(root / AUTO_FILE)}
    for key, row in rows.items():
        previous = old.get(key)
        if previous:
            row["first_seen"] = previous["first_seen"]
            if (
                previous["kind"] in {"unsold", "history", "hidden"}
                and previous["kind"] != row["kind"]
            ):
                row["first_seen"] = today.isoformat()
        if not row["first_seen"]:
            row["first_seen"] = today.isoformat()
        if row["kind"] == "auto":
            # Keep the actual first decision, even after the group has moved or disappeared.
            row["recognised"] = (
                "existing"
                if key in previously_known
                else row["first_seen"]
                if row["provider"] == "jc-full"
                else today.isoformat()
            )
            row["recognised"] = records.setdefault(key, row)["recognised"]
        if row["kind"] in ("review", "wait", "auto"):
            row["example"] = _shown(db, names, row)
            if plain := _PLAIN.get(row["reason"]):
                row["reason"] += f"（{plain}）"

    _save(root / AUTO_FILE, records.values())
    _save(root / DAILY_FILE, rows.values())
