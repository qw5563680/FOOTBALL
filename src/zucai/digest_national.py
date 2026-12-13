"""National identity gaps from the current official sale roster and stored matches."""

from collections import defaultdict

from zucai.digest_context import _table, kickoff_day, latest_catalog_rows
from zucai.digest_display import _instant, _text
from zucai.national_match_links import current_national_pair
from zucai.national_team_scope import NATIONS, jc_national_competitions, senior_competitions
from zucai.nations import identities, senior_approval_records
from zucai.sources.apif_aliases import binding_scope_allows


def _on_sale(row, at):
    return (
        row.get("matchStatus") == "Selling"
        and row.get("sellStatus") in {"1", "2"}
        and row.get("jc_num")
        and row.get("match_id", "").startswith("jc:")
        and row.get("league") in jc_national_competitions()
        and kickoff_day(row) is not None
        and _instant(row["kickoff_utc"]) > at
    )


def _approved_names():
    new, _ = senior_approval_records()
    old = {entry["canonical"]: key for key, entry in identities()["teams"].items()}
    scoped = defaultdict(list)
    for key, entry in new.items():
        scoped[entry["canonical"]].append((key, entry))
    return old, scoped


def _connected(teams, played, team_id, *, league, kickoff, old, scoped):
    team = teams.get(team_id)
    if not team:
        return False
    name = team["name"]
    candidates = scoped.get(name, [(old[name], None)] if name in old else ())
    connected = set()
    for key, entry in candidates:
        if (
            entry is not None
            and league != "国际赛"
            and not binding_scope_allows(entry, league, kickoff_utc=kickoff)
        ):
            continue
        for competition, stamp in played.get(team_id, ()):
            if f"apif:{competition}:team:{key}" in team["aliases"] and (
                entry is None or binding_scope_allows(entry, competition, kickoff_utc=stamp)
            ):
                connected.add(key)
    return len(connected) == 1


def national_digest_lines(archive, feed, catalog, at):
    sales = [row for row in latest_catalog_rows(catalog) if _on_sale(row, at)]
    if not sales:
        return [], []
    teams = {row["id"]: row for row in _table(archive, feed, "teams")}
    sales_ids = {row["match_id"] for row in sales}
    matches = {}
    played = {}
    for row in _table(archive, feed, "matches"):
        if row["source"] == "jc" and row["match_id"] in sales_ids:
            matches[row["match_id"]] = row
        elif row["source"] == "apif" and row["league"] in senior_competitions().values():
            matches[row["match_id"]] = row
            if row["status"] == "finished" and _instant(row["kickoff_utc"]) < at:
                for side in ("home", "away"):
                    played.setdefault(row[f"{side}_team_id"], set()).add(
                        (row["league"], row["kickoff_utc"])
                    )
    old, scoped = _approved_names()
    missing, unmatched = set(), []
    for sale in sales:
        match = matches.get(sale["match_id"], {})
        current = matches.get(match.get("counterpart_id"))
        paired = (
            match
            and current
            and current["status"] != "cancelled"
            and _instant(match["kickoff_utc"]) == _instant(sale["kickoff_utc"])
            and current_national_pair(match, current, fixtures=matches.values())
        )
        league = current["league"] if paired else sale["league"]
        for side in ("home", "away"):
            key = match.get(f"{side}_team_id")
            if not _connected(
                teams,
                played,
                key,
                league=league,
                kickoff=sale["kickoff_utc"],
                old=old,
                scoped=scoped,
            ):
                missing.add(teams.get(key, {}).get("name") or sale.get(side) or "队名未记录")
        if not paired and sale["league"] != NATIONS:
            unmatched.append(f"{_text(sale['jc_num'])}（{_text(sale['match_id'])}）")
    names = "、".join(map(_text, sorted(missing)))
    headline = [f"国家队比赛有 {len(missing)} 支球队的历史还没接上：{names}。"] if missing else []
    anomaly = [f"- 国家队比赛赛事口径未对上：{'、'.join(sorted(unmatched))}。"] if unmatched else []
    return headline, anomaly
