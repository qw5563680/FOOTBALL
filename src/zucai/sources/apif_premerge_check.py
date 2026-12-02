"""Read archived API-Football fixtures for premerge review. All findings are leads."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from zucai.league_registry import load_registry
from zucai.sources.api_football import API, FINISHED, STATES
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_identity_guard import legacy_origin_leagues, load_geography
from zucai.sources.fdorg_verify import _active
from zucai.sources.football_data_org import _id, _team
from zucai.sources.teams import normalize_team

_SIDECAR = ".meta.json"
_ARCHIVED_TEAMS = "state/teams.jsonl"
_ORIGINAL = re.compile(r"fixtures(?:_[^/]+)?\.json")
_LEG = re.compile(r"(?:\s+|\s*[-–:,()]\s*)(1st|2nd|first|second) leg\)?$")
_FINAL = re.compile(r"finals?")
_ORDINAL_FINAL = re.compile(r"(?:1/)?(\d+)(?:th|nd|rd)?[- ]+finals?")
_KNOCKOUT = re.compile(
    r"(?:\d+(?:st|nd|rd|th) (?:qualifying |preliminary )?round|"
    r"round (?:of )?\d+|(?:preliminary|qualifying|knockout) round(?: - \d+)?|"
    r"qualification round \d+|(?:qualifying |knockout round )?play-?offs?(?: round)?|"
    r"(?:(?:inter-)?zonal )?(?:(?:quarter|semi)[- ]?)?finals?)"
)
_DRAWABLE = FINISHED | {"NS", "1H", "HT", "2H", "ET", "BT", "P", "LIVE"}
_SINGLE_LEG_CUPS = {
    # Domestic cups and single-match super cups in the reviewed archive.
    "45",
    "66",
    "81",
    "90",
    "102",
    "105",
    "115",
    "526",
    "528",
    "529",
    "531",
    "547",
}


def _utc(value):
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("missing time offset")
    return instant.astimezone(UTC)


def _safe_read(root, relative):
    path = root / relative
    if not path.resolve().is_relative_to(root) or any(
        parent.is_symlink() for parent in (path, *path.parents) if parent.is_relative_to(root)
    ):
        raise ValueError("unsafe_original_path")
    return path.read_bytes()


def _originals(root, manifest):
    paths = {
        path.relative_to(root).as_posix()
        for pattern in (
            "state/catalogue/*/backfill/api-football/*/fixtures*.json*",
            "state/catalogue/*/api-football/*/fixtures*.json*",
            "raw/api-football/*/fixtures*.json*",
            "data/raw/api-football/*/fixtures*.json*",
            "api-football/*/fixtures*.json*",
            "*/fixtures*.json*" if root.name == "api-football" else "api-football/fixtures*.json*",
        )
        for path in root.glob(pattern)
    }
    paths.update(
        key
        for key in manifest
        if re.fullmatch(
            r"state/catalogue/[^/]+/(?:backfill/)?api-football/[^/]+/fixtures[^/]*", key
        )
    )
    return sorted(
        {
            name
            for path in paths
            if _ORIGINAL.fullmatch(Path(name := path.removesuffix(_SIDECAR)).name)
        }
    )


def _read_original(root, name, manifest):
    raw, sidecar = (_safe_read(root, path) for path in (name, name + _SIDECAR))
    digest = sha256(raw).hexdigest()
    hashes = manifest["files"] if manifest is not None else {}
    if (
        manifest is not None
        and name.startswith("state/catalogue/")
        and (
            hashes.get(name) != digest or hashes.get(name + _SIDECAR) != sha256(sidecar).hexdigest()
        )
    ):
        raise ValueError("manifest_hash_mismatch")
    metadata = json.loads(sidecar)
    if metadata.get("sha256") != digest:
        raise ValueError("original_hash_mismatch")
    url = urlsplit(metadata["url"])
    request = dict(parse_qsl(url.query, strict_parsing=True))
    if (
        f"{url.scheme}://{url.netloc}{url.path}" != f"{API}/fixtures"
        or metadata.get("status_code") != 200
    ):
        raise ValueError("non_successful_fixtures_original")
    doc = json.loads(raw)
    params, paging, rows = doc["parameters"], doc["paging"], doc["response"]
    if (
        doc.get("get") != "fixtures"
        or doc.get("errors") not in ([], {})
        or not isinstance(rows, list)
        or doc.get("results") != len(rows)
        or {k: str(v) for k, v in params.items() if k != "page"}
        != {k: v for k, v in request.items() if k != "page"}
        or not 1 <= paging["current"] <= paging["total"]
        or str(paging["current"]) != request.get("page", "1")
        or "page" in params
        and str(params["page"]) != str(paging["current"])
    ):
        raise ValueError("invalid_fixtures_page")
    captured = _utc(metadata["fetched_at_utc"])
    if name in hashes and captured > _utc(manifest["created_utc"]):
        raise ValueError("capture_after_archive_manifest")
    return rows, request, captured, digest


def _text(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _score(value):
    pair = tuple((value or {}).get(side) for side in ("home", "away"))
    return pair if all(type(n) is int and n >= 0 for n in pair) else None


@dataclass(frozen=True)
class Fixture:
    match_id: str
    code: str
    season: int
    when: datetime
    status: str
    round: str
    city: str
    venue: str
    home: int
    away: int
    goals: tuple | None
    penalties: tuple | None
    original: str = field(compare=False)
    digest: str = field(compare=False)

    def opponent(self, team):
        return self.away if team == self.home else self.home

    def difference(self, team, score):
        return score[0] - score[1] if team == self.home else score[1] - score[0]

    def evidence(self, team):
        return dict(
            match_id=self.match_id,
            competition_code=self.code,
            season=self.season,
            kickoff_utc=self.when.isoformat(),
            round=self.round,
            status=self.status,
            home_team_id=str(self.home),
            away_team_id=str(self.away),
            opponent_id=str(self.opponent(team)),
            city=self.city,
            venue=self.venue,
            goals=self.goals,
            penalties=self.penalties,
            path=self.original,
            sha256=self.digest,
        )


def _fixture(row, request, original, digest):
    fixture, league, teams = row["fixture"], row["league"], row["teams"]
    mid, code, season = _id(fixture["id"]), _id(league["id"]), league["season"]
    home, _ = _team(teams["home"])
    away, _ = _team(teams["away"])
    when = _utc(fixture["date"])
    status = fixture["status"]["short"].upper()
    if (
        mid is None
        or code is None
        or home == away
        or type(season) is not int
        or status not in STATES
        or when.timestamp() != fixture["timestamp"]
        or str(code) != request.get("league", str(code))
        or str(season) != request.get("season", str(season))
        or when.date().isoformat() != request.get("date", when.date().isoformat())
        or str(mid) != request.get("id", str(mid))
    ):
        raise ValueError("invalid_fixture_row")
    venue, score = fixture.get("venue") or {}, row.get("score") or {}
    goals = _score(row.get("goals")) or _score(score.get("fulltime"))
    if status in {"AET", "PEN"} and _score(row.get("goals")) is None:
        extra = _score(score.get("extratime"))
        goals = tuple(a + b for a, b in zip(goals, extra, strict=True)) if goals and extra else None
    return Fixture(
        f"apif:{mid}",
        str(code),
        season,
        when,
        status,
        _text(league.get("round")),
        _text(venue.get("city")),
        _text(venue.get("name")),
        home,
        away,
        goals,
        _score(score.get("penalty")),
        original,
        digest,
    )


def _archive(root, manifest, active_ids):
    latest, issues, read, observed = {}, [], 0, set()
    for name in _originals(root, manifest["files"] if manifest is not None else {}):
        try:
            rows, request, capture, digest = _read_original(root, name, manifest)
        except FileNotFoundError:
            issues.append(dict(path=name, reason="original_missing"))
            continue
        except (AttributeError, KeyError, TypeError, ValueError, OSError) as exc:
            reason = (
                str(exc)
                if str(exc)
                in {
                    "unsafe_original_path",
                    "manifest_hash_mismatch",
                    "original_hash_mismatch",
                    "non_successful_fixtures_original",
                    "invalid_fixtures_page",
                    "capture_after_archive_manifest",
                }
                else "invalid_original_or_sidecar"
            )
            issues.append(dict(path=name, reason=reason))
            continue
        read += 1
        for number, row in enumerate(rows, 1):
            try:
                game = _fixture(row, request, name, digest)
            except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
                issues.append(dict(path=name, row=number, reason="invalid_fixture_row"))
                continue
            observed.add(game.code)
            old = latest.get(game.match_id)
            if old is None or capture > old[0]:
                latest[game.match_id] = (capture, game)
            elif capture == old[0] and old[1] != game:
                latest[game.match_id] = (capture, None)
                issues.append(
                    dict(path=name, match_id=game.match_id, reason="conflicting_captures")
                )
    games = sorted(
        (
            game
            for _, game in latest.values()
            if game is not None and not active_ids.isdisjoint((game.home, game.away))
        ),
        key=lambda game: (game.when, game.match_id),
    )
    return games, dict(originals_read=read, issues=issues), observed


def _stored_bindings(root, manifest, leagues):
    bindings = defaultdict(lambda: defaultdict(set))
    if manifest is None or _ARCHIVED_TEAMS not in manifest["files"]:
        return bindings
    raw = _safe_read(root, _ARCHIVED_TEAMS)
    if sha256(raw).hexdigest() != manifest["files"][_ARCHIVED_TEAMS]:
        raise ValueError("归档球队表校验值不符")
    columns = manifest["columns"]["teams"]
    lines = raw.splitlines()
    if len(lines) != manifest["counts"]["teams"]:
        raise ValueError("归档球队表行数不符")
    for line in lines:
        team = dict(zip(columns, json.loads(line), strict=True))
        if team["name"].startswith(("apif:", "fdorg:")):
            continue
        for alias in json.loads(team["aliases"] or "[]"):
            binding = re.fullmatch(r"apif:(.+):team:([1-9][0-9]*)", alias)
            if binding and binding[1] in leagues:
                bindings[binding[1]][int(binding[2])].add(normalize_team(team["name"]))
    return bindings


def _round(game):
    label = game.round.casefold()
    leg = None
    if match := _LEG.search(label):
        label = label[: match.start()].rstrip(" -–:,()")
        leg = 1 if match[1] in {"1st", "first"} else 2
    if match := _ORDINAL_FINAL.fullmatch(label):
        label = f"round of {2 * int(match[1])}"
    return label, leg


def _tie_format(code, season, label):
    """Returns expected legs for known rounds. Unresolved formats stay unclassified."""
    if not _KNOCKOUT.fullmatch(label):
        return None
    final = bool(_FINAL.fullmatch(label))
    semi = label.startswith("semi")
    quarter = label.startswith("quarter")
    if code in _SINGLE_LEG_CUPS:
        return 1
    if code in {"2", "3", "848"}:
        # UEFA centralized 2019/20 and used single-leg qualifying ties in 2020/21.
        if final or season == 2019 and (quarter or semi):
            return 1
        if season == 2019 and code == "3" and label == "round of 16":
            return None  # Mixed formats after the interruption.
        if season == 2020 and ("qualifying" in label or "play" in label):
            return None  # Format varied by tournament and qualification round.
        return 2
    if code in {"48", "96", "137", "143"}:
        if code == "48" and season == 2020:
            return 1
        if code == "143" and season < 2019:
            return 1 if final else None
        return 2 if semi else 1
    if code == "13":
        return 1 if final and season >= 2019 else 2
    if code == "17":
        if any(word in label for word in ("preliminary", "qualif", "play")):
            return 1
        if season == 2023 or season < 2020 or season == 2022 and final:
            return 2
        return 1 if 2020 <= season <= 2022 or final or quarter or semi else 2
    if code == "18":
        if final or 2021 <= season <= 2022:
            return 1
        if "zonal" in label:
            return 2
        if any(word in label for word in ("preliminary", "play")):
            return 2 if season <= 2020 else 1
        if season >= 2024:
            return 2  # Mixed 2025 ties require both reciprocal fixtures as evidence.
    if code == "294":
        if final and 2019 <= season <= 2022 or semi and (season == 2019 or season >= 2024):
            return 2
        return 1 if season >= 2019 else None
    return None


def _elimination(legs, team):
    if not legs or any(game.status not in FINISHED or game.goals is None for game in legs):
        return None
    last = legs[-1]
    label, _ = _round(last)
    expected = _tie_format(last.code, last.season, label)
    leg_order = [_round(game)[1] for game in legs]
    if expected is None and leg_order == [1, 2]:
        expected = 2  # Explicit reciprocal legs are also evidence of the format.
    if expected != len(legs):
        return None
    if expected == 1 and leg_order != [None]:
        return None
    if expected == 2 and (
        legs[0].when >= last.when
        or legs[0].home != last.away
        or legs[0].status != "FT"
        or leg_order not in ([None, None], [1, 2], [None, 2], [1, None])
    ):
        return None
    difference = sum(game.difference(team, game.goals) for game in legs)
    if last.status == "PEN":
        return (
            "shootout"
            if not difference and last.penalties and last.difference(team, last.penalties) < 0
            else None
        )
    if difference < 0:
        return "aggregate" if expected == 2 else "score"
    if not difference and expected == 2 and last.code in {"2", "3"} and last.season < 2021:
        # In those seasons UEFA broke an aggregate tie by away goals before penalties.
        own_away = sum(game.goals[1] for game in legs if game.away == team)
        rival_away = sum(game.goals[1] for game in legs if game.home == team)
        return "away_goals" if own_away < rival_away else None
    return None


def _round_leads(games, team):
    rounds = defaultdict(list)
    for game in games:
        label, _ = _round(game)
        if game.code == "18" and game.season == 2023 and label in {"semi-finals", "semifinals"}:
            continue  # Provider uses the same label for the ASEAN zonal semis and final.
        if game.status in _DRAWABLE and (
            _KNOCKOUT.fullmatch(label) or re.search(r" - \d+$", label)
        ):
            rounds[game.season, label].append(game)
    for (season, label), games_in_round in rounds.items():
        pairings = defaultdict(list)
        for game in games_in_round:
            pairings[game.opponent(team)].append(game)
        if len(pairings) > 1:
            yield "same_round_multiple_opponents", games_in_round, dict(round=label, season=season)
        for legs in pairings.values():
            if not (decided_by := _elimination(legs, team)):
                continue
            for later in games:
                if (
                    later.when > legs[-1].when
                    and later.season == season
                    and later.status in FINISHED
                    and _round(later)[0] not in {"", label}
                ):
                    yield (
                        "appearance_after_elimination",
                        [*legs, later],
                        dict(
                            eliminated_round=label,
                            decided_by=decided_by,
                        ),
                    )
                    break


def _rest_leads(history, target_ids):
    played = [game for game in history if game.status in FINISHED]
    for index, first in enumerate(played):
        for next_index in range(index + 1, len(played)):
            second = played[next_index]
            interval = second.when - first.when
            if interval >= timedelta(hours=44):
                break
            if first.match_id in target_ids or second.match_id in target_ids:
                yield "short_rest", [first, second], dict(hours=interval.total_seconds() / 3600)


def _geography_leads(history, origins, geography):
    locations = {game.code: geography.by_code("apif", game.code) for game in history}
    formal = {
        location
        for league in origins
        if (location := geography.by_league("apif", league)) is not None
        and location.kind in {"domestic", "national"}
    }
    domestic = {}
    for game in history:
        location = locations[game.code]
        if location is not None and location.kind == "domestic":
            domestic.setdefault(location, game)
    if not formal and len(domestic) > 1:
        yield (
            "geography_conflict",
            list(domestic.values()),
            dict(
                origin_country=None,
                competing_countries=sorted(location.country for location in domestic),
                reason="存档原件的同一编号出现在多个国家的国内赛事",
            ),
        )
    origins_to_check = formal or (set(domestic) if len(domestic) == 1 else set())
    seen = defaultdict(list)
    for game in history:
        seen[game.code].append(game)
    for origin in sorted(origins_to_check, key=lambda item: (item.kind, item.country or "")):
        for code, location in locations.items():
            if location is not None and (reason := geography.compare(origin, location)):
                yield (
                    "geography_conflict",
                    seen[code],
                    dict(
                        origin_country=origin.country,
                        competition_code=code,
                        reason=reason,
                        origin_basis="formal_alias" if formal else "archived_domestic_competition",
                    ),
                )


def _city_leads(history, games, team, origins, geography, registry):
    reference = [
        game
        for game in history
        if game.home == team
        and game.city
        and game.status in FINISHED
        and (location := geography.by_code("apif", game.code)) is not None
        and location.kind == "domestic"
        and registry[game.code]["config"].get("api_type") != "Cup"
    ]
    formal = [game for game in reference if registry[game.code]["config"]["league"] in origins]
    if formal:
        reference = formal
    counts = Counter(game.city.casefold() for game in reference)
    if not counts:
        return
    key, count = counts.most_common(1)[0]
    if count < 3 or count * 2 <= len(reference):
        return
    examples = [game for game in reference if game.city.casefold() == key][:3]
    for game in games:
        if (
            game.home == team
            and game.status in FINISHED
            and game.city
            and game.city.casefold() != key
        ):
            yield (
                "unusual_home_city",
                [game],
                dict(
                    city=game.city,
                    habitual_city=examples[0].city,
                    habitual_city_matches=count,
                    reference_home_matches=len(reference),
                    reference_fixtures=[example.evidence(team) for example in examples],
                    possible_neutral_venue=bool(_FINAL.fullmatch(_round(game)[0]))
                    or game.code == "17"
                    and 2020 <= game.season <= 2022,
                ),
            )


def check_archive(root, codes, aliases):
    """Inspect candidate IDs in the selected fixtures and their archived history."""
    registry = load_registry()
    entries = registry["providers"]["apif"]
    if not codes or len(codes) != len(set(codes)) or any(code not in entries for code in codes):
        raise ValueError("--leagues 须为不重复的已登记 APIF 赛事代码")
    validate_approvals(aliases, require_metadata=True)
    selected = {code: entries[code]["config"]["league"] for code in codes}
    active = defaultdict(dict)
    for league in aliases:
        for key, canonical in _active(aliases, league).items():
            active[int(key)][league] = canonical
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("存档目录不存在")
    manifest = (
        json.loads(_safe_read(root, "feed_manifest.json"))
        if (root / "feed_manifest.json").exists()
        else None
    )
    stored = _stored_bindings(root, manifest, selected.values())
    keys = set(active).union(*(league.keys() for league in stored.values()))
    games, coverage, observed = _archive(root, manifest, keys)
    histories = defaultdict(list)
    for game in games:
        for team in (game.home, game.away):
            if team in keys:
                histories[team].append(game)
    geography = load_geography(registry)
    candidates, leads = [], []
    for code, league in selected.items():
        for team in sorted(histories.keys() | stored[league].keys()):
            history = histories[team]
            names = active.get(team, {})
            key = str(team)
            sources = {
                name
                for name in names
                if league in aliases and "binding_scope" not in aliases[name][key]
            }
            direct = aliases[league][key] if league in names else None
            bindings = stored[league].get(team, set())
            if direct is None and not sources and not bindings:
                continue
            matching = [
                game
                for game in history
                if game.code == code
                and (
                    bindings
                    or direct is None
                    or binding_scope_allows(direct, league, kickoff_utc=game.when.isoformat())
                )
            ]
            if not matching and not bindings:
                continue
            formal_names = set(names.values())
            canonicals = formal_names | bindings
            canonical = next(iter(canonicals)) if len(canonicals) == 1 else None
            if canonical is None:
                coverage["issues"].append(
                    dict(
                        reason="conflicting_candidate_identities",
                        team_id=key,
                        league=league,
                    )
                )
            origins = sorted(
                set().union(*(legacy_origin_leagues(aliases, name, key) for name in sources))
            )
            if direct and "binding_scope" in direct and not origins:
                origins = [league]
            ids = {game.match_id for game in matching}
            candidate = dict(
                target_code=code, target_league=league, team_id=key, canonical=canonical
            )
            candidates.append(
                dict(
                    candidate,
                    origin_leagues=origins,
                    target_match_ids=sorted(ids),
                    candidate_basis="archived_binding" if bindings else "formal_alias",
                    archived_canonicals=sorted(bindings),
                    formal_canonicals=sorted(formal_names),
                )
            )
            if not matching:
                coverage["issues"].append(
                    dict(
                        reason="no_original_for_archived_binding",
                        team_id=key,
                        league=league,
                    )
                )
            checks = (
                _geography_leads(history, origins, geography),
                _round_leads([game for game in history if game.code == code], team),
                _rest_leads(history, ids),
                _city_leads(history, matching, team, origins, geography, entries),
            )
            for group in checks:
                for kind, witnesses, detail in group:
                    leads.append(
                        dict(
                            candidate,
                            kind=kind,
                            **detail,
                            fixtures=[game.evidence(team) for game in witnesses],
                        )
                    )
    coverage.update(
        missing_selected_leagues=sorted(set(selected) - observed, key=int),
        selected_leagues_without_alias_key=[
            code for code, league in selected.items() if league not in aliases
        ],
        leagues_without_geography=sorted(
            {game.code for game in games if geography.by_code("apif", game.code) is None},
            key=int,
        ),
    )
    return dict(
        operation="apif-premerge-check",
        requests=0,
        identity_conclusions=[],
        candidates=candidates,
        leads=leads,
        coverage=coverage,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--leagues", required=True, help="逗号分隔的 APIF 赛事代码")
    parser.add_argument("--aliases-file", type=Path, default=ALIASES)
    args = parser.parse_args(argv)
    try:
        aliases = json.loads(args.aliases_file.read_bytes())
        report = check_archive(
            args.archive, [code.strip() for code in args.leagues.split(",")], aliases
        )
    except (KeyError, ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
