"""An offline fixture makes every coaching and transfer report bucket countable by hand."""

import hashlib
import json
from pathlib import Path

from zucai.db import get_engine, init_db, session_scope
from zucai.models import CoachTenure, Match, MatchLineup, Team
from zucai.stats_people_report import main
from zucai.stats_people_store import migrate_people
from zucai.stats_storage import write_audit

AS_OF = "2026-12-10T00:00:00+00:00"
OBSERVED = "2026-12-08T02:00:00+00:00"
PAST = "2026-12-07T18:00:00+00:00"
NEWER = "2026-12-08T04:00:00+00:00"
MISSING_COACH = "2026-12-08T06:00:00+00:00"


def _receipt(team, endpoint, result, time=OBSERVED, *, national=False):
    return dict(
        endpoint=endpoint,
        record_key=f"team:{team}:capture:{time}",
        captured_utc=time,
        outcome=result,
        detail={"national": national, "requests": 1, "pages": 1},
    )


def _tenure(session, team, coach, *, start="2026-08-01", end=None, observed=OBSERVED):
    session.add(
        CoachTenure(
            provider="apif",
            record_key=f"{team}:{coach}:{start}:{end}",
            provider_team_id=team,
            coach_id=coach,
            coach_name=f"教练{coach}",
            start_date=start,
            end_date=end,
            end_available_utc=observed if end else None,
            captured_utc=observed,
            available_utc=observed,
            last_captured_utc=observed,
            availability_basis="captured",
            raw_sha256="a" * 64,
            raw_location="fixture",
        )
    )


def _lineup(session, team, coach, *, match_id=None, kickoff=PAST, captured=OBSERVED, version=1):
    fixture = match_id or team
    key = f"apif:{fixture}"
    if not session.get(Match, key):
        session.add(
            Match(
                match_id=key,
                source="apif",
                league="英超",
                kickoff_utc=kickoff,
                status="finished",
                home_team_id=team,
                away_team_id=99,
            )
        )
        session.flush()
    content = {} if coach is None else {"coach": {"id": coach}}
    session.add(
        MatchLineup(
            provider="apif",
            provider_fixture_id=str(fixture),
            endpoint="lineups",
            record_key="home:team",
            provider_team_id=team,
            match_id=key,
            team_id=team,
            role="team",
            side="home",
            period_basis="90",
            extra_time_included=False,
            eligible_90=True,
            captured_before_kickoff=False,
            captured_utc=captured,
            available_utc=None,
            availability_basis="backfilled",
            value=content,
            raw_value=content,
            raw_sha256=hashlib.sha256(f"{fixture}:{version}".encode()).hexdigest(),
            raw_location="fixture",
            parser_version="test",
            version=version,
        )
    )


def test_offline_report_counts_receipts_coaches_and_latest_lineups(tmp_path, capsys):
    database = tmp_path / "fixtures.db"
    engine = get_engine(database)
    init_db(engine)
    migrate_people(engine)
    with session_scope(engine) as session:
        session.add_all(Team(id=i, name=f"球队{i}") for i in (1, 2, 3, 4, 5, 6, 7, 8, 99))
        session.flush()
        for team in range(1, 8):
            _tenure(session, team, team + 10)
        # Latest lineup version for team 1 agrees, and an earlier appointment is irrelevant.
        _tenure(session, 1, 111, start="2026-07-01")
        _lineup(session, 1, 111)
        _lineup(session, 1, 11, captured=NEWER, version=2)
        # Team 2 disagrees. Its exact-cutoff correction is invisible.
        _lineup(session, 2, 222)
        _lineup(session, 2, 12, captured=AS_OF, version=2)
        # A newer lineup without a coach cannot borrow an older lineup's coach.
        _lineup(session, 3, 13)
        _lineup(session, 3, None, match_id=33, kickoff=NEWER, captured=MISSING_COACH)
        # Same-month co-incumbents are ambiguous even if one agrees with the lineup.
        _lineup(session, 4, 14)
        _tenure(session, 4, 44)
        # Team 5 has one distinct coach despite two open spells; the other has since left.
        _tenure(session, 5, 15, start="2026-11-01")
        _tenure(session, 5, 55)
        _tenure(session, 5, 55, end="2026-11-01")
        # Team 6 has two current coaches but no lineup.
        _tenure(session, 6, 66)
        # Team 7 has no full coach response at the cutoff.
        _lineup(session, 7, 17)
        # There is a lineup for team 8, but a full, empty coach response.
        _lineup(session, 8, 18)
    engine.dispose()
    audit = tmp_path / "audit.csv"
    write_audit(
        audit,
        [
            *[_receipt(team, "coachs", "ok") for team in range(1, 7)],
            _receipt(7, "coachs", "ok", AS_OF),
            _receipt(8, "coachs", "empty"),
            _receipt(1, "transfers", "empty"),
            _receipt(1, "transfers", "ok", AS_OF),
            _receipt(2, "transfers", "empty", national=True),
            _receipt(3, "transfers", "empty"),
            _receipt(3, "transfers", "ok", NEWER),
            _receipt(4, "transfers", "partial"),
            _receipt(5, "transfers", "error"),
        ],
    )
    unchanged = database.read_bytes(), audit.read_bytes()
    aliases = tmp_path / "aliases.json"
    aliases.write_text("{}", encoding="utf-8")
    args = [
        "--db",
        str(database),
        "--audit",
        str(audit),
        "--as-of",
        AS_OF,
        "--aliases",
        str(aliases),
    ]
    assert main(args) == 0
    output = capsys.readouterr().out
    assert main(args) == 0
    assert capsys.readouterr().out == output
    assert json.loads(output) == {
        "as_of_utc": AS_OF,
        "coaches_with_lineup": {"consistent": 1, "different": 1, "incomparable": 4},
        "coaches_without_lineup": {"one_active": 1, "multiple_active": 1},
        "clubs_with_transfer_receipt": 2,
        "clubs_with_empty_transfers": 1,
        "identity_approvals": {
            "origin": "explicit_snapshot",
            "sha256": hashlib.sha256(aliases.read_bytes()).hexdigest(),
        },
        "unresolved_current_team_ids": {
            "label": "解析不出当前行号的记录数",
            "records": 13,
            "by_reason": {
                "no_approved_binding": {"count": 13, "label": "这个供应商编号没有有效批准"}
            },
        },
    }
    assert (database.read_bytes(), audit.read_bytes()) == unchanged
    assert not list(Path(tmp_path).glob("*.db-*"))
