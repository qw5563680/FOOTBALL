"""Offline JC full names, repeat evidence and daily review notices."""

import csv
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from test_t54_jc_aliases import CAPTURED, candidate_file, schedule_body
from test_t54_jc_aliases import database as database
from zucai.models import Match
from zucai.sources.results import SportteryResults
from zucai.sources.sporttery import SportteryCalculator, save_schedule
from zucai.sources.sporttery_aliases import candidate_transaction


@pytest.mark.parametrize(
    "kind", ["exact", "empty", "ambiguous", "no_fc", "short", "empty_short", "vetoed"]
)
def test_full_name_is_literal_unique_and_has_games(database, kind, monkeypatch):
    path = Path(database.url.database)
    body = schedule_body("短名")
    row = body["value"]["matchInfoList"][0]["subMatchList"][0]
    row.update(leagueAbbName="荷乙", homeTeamAllName="埃因霍温FC", awayTeamAllName="芬兰")
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO teams VALUES(1,?,?)",
            ("埃因霍温" if kind == "no_fc" else "埃因霍温FC", "[]"),
        )
        db.execute(
            "INSERT INTO teams VALUES(2,'另一支',?)",
            (json.dumps(["埃因霍温FC"] if kind == "ambiguous" else []),),
        )
        db.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES('jc:100','jc','荷乙',?,1148,'2026-11-02T02:00:00Z',"
            "'finished')",
            (2 if kind == "empty" else 1,),
        )
        if kind in ("short", "empty_short"):
            db.execute("INSERT INTO teams VALUES (3,'短名','[]')")
            if kind == "short":
                db.execute("UPDATE matches SET home_team_id=3")
            else:
                del row["homeTeamAllName"]
    if kind == "vetoed":
        monkeypatch.setattr(
            "zucai.identity_veto.EXCLUDED", frozenset({("jc-full", "荷乙", "短名")})
        )
    calculator = SportteryCalculator()
    fixtures = calculator.parse(json.dumps(body).encode(), captured=CAPTURED)
    calculator.session.close()
    with candidate_transaction(database, run_id="offline") as (s, names, uses):
        save_schedule(
            s, fixtures, CAPTURED, aliases={}, alias_candidates=names, other_name_uses=uses
        )
        owner = s.get(Match, fixtures[0].match_id).home_team_id
    uses_path = path.parent / "state/audit/jc_full_names.csv"
    if kind == "exact":
        assert owner == 1 and not candidate_file(database).exists()
        from zucai.digest_teams import team_lines
        from zucai.identity_review import DAILY_FILE, write_review

        write_review(path, CAPTURED.date(), apif_aliases={}, fdorg_aliases={}, fd_aliases={})
        text = "\n".join(team_lines(path.parent, {"files": {DAILY_FILE: ""}}, CAPTURED))
        assert "程序自己认了 1 支" in text and "官方全名埃因霍温FC" in text
        assert "短名" in text and fixtures[0].match_id in text
        (record,) = csv.DictReader(uses_path.read_text().splitlines())
        assert record["full_name"] == "埃因霍温FC" and record["raw_name"] == "短名"
        assert record["match_id"] == fixtures[0].match_id
        # The same fixture is later observed without the long name.
        with candidate_transaction(database, run_id="again") as (s, names, _):
            save_schedule(
                s,
                [replace(fixtures[0], home_full=None)],
                CAPTURED,
                aliases={},
                alias_candidates=names,
            )
            assert s.get(Match, fixtures[0].match_id).home_team_id == 1
        with sqlite3.connect(path) as db:
            assert (
                json.loads(db.execute("select aliases from teams where id=1").fetchone()[0]) == []
            )
    elif kind == "short":
        assert owner == 3 and not uses_path.exists()
    else:
        assert owner not in (1, 2) and not uses_path.exists()
        assert json.loads(candidate_file(database).read_bytes())["荷乙"]["短名"]["team_id"] == owner


def test_results_page_has_its_own_fields_for_the_full_names():
    """The page on sale says homeTeamAllName, the real results page allHomeTeam."""
    source = SportteryResults()
    (game,) = source.parse(Path("data/fixtures/t65/jc-one-result-real.json").read_bytes())
    source.session.close()
    assert (game.home_full, game.away_full) == ("加的夫城", "切尔西")
