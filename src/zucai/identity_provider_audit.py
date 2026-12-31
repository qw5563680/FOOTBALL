"""T237-2 provider evidence. The comparison never authorizes an identity binding."""

import csv
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from operator import itemgetter
from pathlib import Path
from typing import NamedTuple

from zucai.apif_identity_metrics import FIELDS
from zucai.identity_fd_witness import IDENTITY_MATCHES

_IGNORED = frozenset(
    "fc cf sc ac afc cd sv vv fk if ff bk ud club de the as ssc us sk ik il rc sd ca ec".split()
)


def _normalize(name):
    name = name.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("ß", "ss")
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.sub("[^a-z0-9 ]", " ", plain).split()
    return " ".join(sorted([w for w in words if w not in _IGNORED] or words))


class _Appearance(NamedTuple):
    league: str
    season: str
    time: float
    home: str
    away: str


def _read(path):
    fixtures = {}
    labels = defaultdict(Counter)
    history = defaultdict(lambda: defaultdict(list))
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("身份比赛审计字段无效")
        for r in reader:
            if None in r or any(v is None for v in r.values()):
                raise ValueError("身份比赛审计行无效")
            mid = "apif:" + r["provider_match_id"]
            h, a = r["home_provider_id"], r["away_provider_id"]
            league, ko = r["league"], r["kickoff_utc"]
            # The last observation supplies the match. Count each recorded pairing once.
            fixtures[mid] = _Appearance(
                league, r["season"], datetime.fromisoformat(ko).timestamp(), h, a
            )
            if (mid, h, a) in seen:
                continue
            seen.add((mid, h, a))
            for pid, label in ((h, r["home"]), (a, r["away"])):
                labels[pid][label] += 1
                history[pid][league].append((ko[:10], mid))
    return fixtures, labels, history


def _proof(db, fixtures, groups):
    relevant = set().union(*groups.values())
    rounds = {
        mid.removeprefix("apif:"): label
        for mid, label in db.execute("""
        SELECT provider_match_id,round_label FROM match_rounds
        WHERE provider='apif' AND trim(round_label)<>''""")
    }
    played = set()
    by_round = defaultdict(lambda: defaultdict(set))
    for mid, g in fixtures.items():
        if g.home not in relevant and g.away not in relevant:
            continue
        played.add(frozenset((g.home, g.away)))
        label = rounds.get(mid.removeprefix("apif:"))
        if label and g.season:
            for p, q in ((g.home, g.away), (g.away, g.home)):
                by_round[p][g.league, g.season, label].add(q)

    def separate(a, b):
        if frozenset((a, b)) in played:
            return True
        left, right = by_round[a], by_round[b]
        return any(x != y for k in left.keys() & right.keys() for x in left[k] for y in right[k])

    return separate


def _name_checks(db, state, fixtures, labels, history, report):
    geo = state.clubs.geography
    locations = {}
    candidates = defaultdict(set)

    def evidence(pid):
        return dict(
            names=labels[pid],
            owners=sorted(v[0] for v in state.owners.get(pid, {}).values()),
            leagues={
                lg: [len(v), min(v)[0], max(v)[0], min(v)[1]] for lg, v in history[pid].items()
            },
        )

    for pid, leagues in history.items():
        countries, continents = set(), set()
        for league in leagues:
            if league not in locations:
                locations[league] = (
                    geo.by_league("apif", league)
                    or geo.by_league("fd", league)
                    or geo.by_league("fdorg", league)
                )
            loc = locations[league]
            if loc and loc.kind == "domestic":
                countries.add(loc.country)
            elif loc and loc.kind != "national":
                continents.add(loc.confederation)
        home = {
            conf for conf, members in geo.confederations.items() if countries.intersection(members)
        }
        if len(countries) > 1 or len(continents) > 1 or home and continents - home:
            report("跨国或跨洲", [pid, sorted(countries), sorted(continents)], evidence(pid))
        for country in countries:
            for name in labels[pid]:
                if normalized := _normalize(name):
                    candidates[country, normalized].add(pid)
    groups = {key: ids for key, ids in candidates.items() if len(ids) > 1}
    separate = _proof(db, fixtures, groups)
    distinct = 0
    for (country, name), ids in groups.items():
        if all(separate(a, b) for a, b in combinations(ids, 2)):
            distinct += 1
        else:
            report(
                "同国同名不同号",
                [country, name, sorted(ids, key=int)],
                {pid: evidence(pid) for pid in ids},
            )
    return distinct


def _index(db, state):
    ko = {}
    good = Counter()
    wrong = defaultdict(list)
    for fixture, league, mid, k, h, a, ht, at in db.execute("""
        SELECT provider_fixture_id,league,match_id,kickoff_utc,home_provider_id,
          away_provider_id,home_team_id,away_team_id FROM apif_fixture_index"""):
        ko["apif:" + str(fixture)] = datetime.fromisoformat(k).timestamp()
        for pid, tid in ((str(h), ht), (str(a), at)):
            if tid in state.owners.get(pid, {}):
                good[league, pid] += 1
            else:
                wrong[league, pid].append([mid, tid])
    return ko, good, wrong


def _compare_matches(fixtures, games, ko, state, pids, names, report):
    api = defaultdict(list)
    appearances, others, paired = Counter(), Counter(), Counter()
    for mid, g in fixtures.items():
        local = games.get(mid)
        if mid in state.excluded or local and local.status == "cancelled":
            continue
        time = local.time if local else ko.get(mid, g.time)
        api[g.league].append((time, mid, g.home, g.away))
        for pid in (g.home, g.away):
            appearances[g.league, pid] += 1
    for rows in api.values():
        rows.sort()
    totals = dict.fromkeys(("两队相同", "只有一队相同", "没找到同场", "接口没有该赛事"), 0)
    for game in games.values():
        if game.source == "apif" or game.status == "cancelled":
            continue
        league = game.league
        home, away = pids[game.home], pids[game.away]
        for side in (home, away):
            for pid in side:
                others[league, pid] += 1
        if league not in api:
            totals["接口没有该赛事"] += 1
            continue
        rows = api[league]
        start = bisect_left(rows, game.time - 36 * 3600, key=itemgetter(0))
        end = bisect_right(rows, game.time + 36 * 3600, key=itemgetter(0))
        near = rows[start:end]
        both = [
            r for r in near if (r[2] in home and r[3] in away) or (r[2] in away and r[3] in home)
        ]
        if both:
            totals["两队相同"] += 1
            for pid in min(both, key=lambda r: abs(r[0] - game.time))[2:]:
                paired[league, pid] += 1
            continue
        known = home | away
        for time, mid, h, a in near:
            if abs(time - game.time) <= 3 * 3600 and (h in known) != (a in known):
                totals["只有一队相同"] += 1
                report(
                    "只有一队相同",
                    [game.mid, mid, h, a],
                    [game.evidence(names), sorted(known), time],
                )
                break
        else:
            totals["没找到同场"] += 1
    return totals, appearances, others, paired


def check_provider(db, database, state, games, names, report):
    pids, bound = defaultdict(set), defaultdict(set)
    for pid, owners in state.owners.items():
        for tid, (_, _, leagues) in owners.items():
            pids[tid].add(pid)
            if leagues:
                bound[tid].add(pid)
    for tid, ids in bound.items():
        if len(ids) > 1:
            report(
                "正式球队绑多个编号",
                [tid, sorted(ids, key=int)],
                dict(
                    team=names[tid],
                    bindings={pid: sorted(state.owners[pid][tid][2]) for pid in ids},
                ),
            )

    path = Path(database).parent / IDENTITY_MATCHES if database else None
    if path is None or not path.exists():
        return dict(audit_present=False)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("身份比赛审计不允许符号链接")
    fixtures, labels, history = _read(path)
    distinct = _name_checks(db, state, fixtures, labels, history, report)
    ko, good, wrong = _index(db, state)
    matches, api, other, paired = _compare_matches(fixtures, games, ko, state, pids, names, report)
    bindings = dict.fromkeys(
        ("对得上", "只有接口有", "只有别的来源有", "双方都没有", "两边都有但对不上"), 0
    )
    for league, entries in state.clubs.aliases.items():
        for pid, entry in entries.items():
            if entry.get("status") not in ("approved", "auto_verified"):
                continue
            key = league, pid
            identity = [league, pid, entry["canonical"]]
            if wrong.get(key):
                report("索引指向别队", identity, sorted(wrong[key]))
            n = max(api[key], good[key] + len(wrong.get(key, ())))
            m = other[key]
            if paired[key] or good[key]:
                bindings["对得上"] += 1
            elif n and m:
                bindings["两边都有但对不上"] += 1
                report("在用对照对不上", identity, dict(api=n, other=m, name=entry.get("name")))
            elif n:
                bindings["只有接口有"] += 1
            elif m:
                bindings["只有别的来源有"] += 1
            else:
                bindings["双方都没有"] += 1
    return dict(audit_present=True, distinct=distinct, bindings=bindings, other_matches=matches)
