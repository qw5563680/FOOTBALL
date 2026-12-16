"""Compare the batch lookup to T66's whole-table rule on offline fixtures."""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from zucai.db import get_engine
from zucai.models import Match, Team
from zucai.sources import fd_apif_counterpart as links
from zucai.sources.fd_counterpart import CounterpartConflict

START = datetime(2026, 1, 1, tzinfo=UTC)
FD = links.FixtureIdentity("fd:1", "fd", "瑞超", 1, 2, START)
API = replace(FD, match_id="apif:1", source="apif", counterpart_id=FD.match_id)
SIBLING = replace(API, match_id="fdorg:1", source="fdorg")
NAMES = {1: "甲", 2: "乙", 3: "丙"}
BINDING = "apif:瑞超:team:1"


@pytest.fixture
def session():
    engine = get_engine(":memory:")
    Team.__table__.create(engine)
    Match.__table__.create(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def seed(session, rows, aliases):
    session.add_all(Team(id=k, name=v, aliases=aliases[k]) for k, v in NAMES.items())
    session.flush()
    session.add_all(Match(**asdict(row)) for row in rows)
    session.flush()


def outcome(check, *args, **kwargs):
    try:
        candidate = check(*args, **kwargs)
    except CounterpartConflict as exc:
        return None, (str(exc), tuple(exc.candidates))
    return candidate.match_id if candidate else None, None


def whole_table(fd, rows, aliases):
    return outcome(links.find_apif_candidate, fd, rows, NAMES, aliases=aliases)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("late", "既有 apif→fd 链接身份或开球窗口不符"),
        ("reverse", "apif 候选不唯一、主客冲突或已知球队不符"),
        ("duplicate", "apif 候选不唯一、主客冲突或已知球队不符"),
        ("distant", "apif→fd 端点已被其他比赛声明"),
        ("second_fd", "apif 对应多个或反向 fd 候选"),
        ("provider", "apif 候选的赛果来源与自身来源不符"),
        ("retarget", "apif 已有不同 counterpart 链接"),
        ("other_api", "apif→fd 端点已被其他比赛声明"),
        ("other_fd", "apif→fd 端点已被其他比赛声明"),
        ("late_sibling", "apif→fd 的 fdorg 同场声明无法唯一复核"),
        ("valid_sibling", None),
        ("late_pointer", "apif→fd 的 fdorg 同场声明无法唯一复核"),
        ("collision", "apif 已知球队缺少唯一的本联赛来源绑定"),
        ("missing", "apif 已知球队缺少唯一的本联赛来源绑定"),
        ("boundary", "apif 对应多个或反向 fd 候选"),
        ("sibling_claim", "apif→fd 端点已被其他比赛声明"),
        ("unchanged", None),
    ],
)
def test_every_fd_and_claim_match_the_whole_table(session, change, reason):
    aliases = {1: [BINDING], 2: ["apif:瑞超:team:2"], 3: []}
    fd, api = FD, API
    extra = [replace(FD, match_id="fd:unmatched", kickoff_utc=START + timedelta(days=10))]
    if change == "late":
        api = replace(API, kickoff_utc=START + timedelta(hours=30))
    elif change == "reverse":
        api = replace(API, home_team_id=2, away_team_id=1)
    elif change in {"duplicate", "distant"}:
        days = 400 if change == "distant" else 0
        extra.append(replace(API, match_id="apif:2", kickoff_utc=START + timedelta(days=days)))
    elif change in {"second_fd", "boundary"}:
        hours = 1
        if change == "boundary":
            api = replace(API, kickoff_utc=START + timedelta(hours=3))
            hours = 6
        extra.append(replace(FD, match_id="fd:2", kickoff_utc=START + timedelta(hours=hours)))
    elif change == "provider":
        api = replace(API, result_provider="fdorg")
    elif change == "retarget":
        api = replace(API, counterpart_id="fd:missing")
    elif change in {"other_api", "other_fd", "sibling_claim"}:
        target = API if change == "other_api" else FD
        if change == "sibling_claim":
            extra.append(SIBLING)
            target = SIBLING
        extra.append(
            replace(FD, match_id="jc:1", source="jc", league="美职", counterpart_id=target.match_id)
        )
    elif change == "valid_sibling":
        extra.append(SIBLING)
    elif change in {"late_sibling", "late_pointer"}:
        sibling = replace(SIBLING, kickoff_utc=START + timedelta(days=30))
        if change == "late_pointer":
            fd = replace(fd, counterpart_id=sibling.match_id)
            sibling = replace(sibling, counterpart_id=None)
        extra.append(sibling)
    elif change == "collision":
        aliases[3].append(BINDING)
    elif change == "missing":
        aliases[1].clear()
    rows = [fd, api, *extra]
    seed(session, rows, aliases)
    index = links._LinkIndex(rows, NAMES, aliases)
    expected = {}
    for row in rows:
        if row.source == "fd":
            wanted = whole_table(row, rows, aliases)
            assert outcome(index.candidate, row) == wanted
            assert (
                outcome(links.apif_candidate, session, session.get(Match, row.match_id)) == wanted
            )
            expected[row.match_id] = wanted
    candidate, failure = expected[fd.match_id]
    assert (failure[0] if failure else None) == reason
    assert candidate == (None if reason else api.match_id)

    claims = []
    for row in rows:
        if row.source != "apif":
            continue
        if row.counterpart_id not in expected:
            error = ("apif→fd 链接目标不存在或来源错误", (row.match_id,))
        else:
            winner, error = expected[row.counterpart_id]
            if error is None and winner != row.match_id:
                error = ("apif→fd 链接无法唯一复核", (row.match_id,))
        claims.append((row.match_id, row.counterpart_id, error))
    assert links.read_archive_training_claims(session) == tuple(claims)
    raw = session.connection().connection.driver_connection
    if claims[0][2] is not None:
        assert outcome(links.validate_apif_fd_links, raw)[1] == claims[0][2]
        assert outcome(links.verified_training_links, session, [api.match_id])[1] == claims[0][2]
    else:
        links.validate_apif_fd_links(raw)
        assert links.verified_training_links(session, [api.match_id]) == [
            (api.match_id, fd.match_id)
        ]


def test_single_candidate_reads_current_bindings_and_claims(session):
    seed(session, [FD, API], {1: [BINDING], 2: ["apif:瑞超:team:2"], 3: []})
    fd = session.get(Match, FD.match_id)
    assert links.apif_candidate(session, fd) is session.get(Match, API.match_id)
    third = session.get(Team, 3)
    third.aliases.append(BINDING)
    with pytest.raises(CounterpartConflict, match="唯一的本联赛来源绑定"):
        links.apif_candidate(session, fd)
    third.aliases.clear()
    session.add(Match(**asdict(replace(API, match_id="apif:other", league="美职"))))
    with pytest.raises(CounterpartConflict, match="端点已被其他比赛声明"):
        links.apif_candidate(session, fd)


def test_only_requested_links_can_block_training(session):
    bad = replace(API, match_id="apif:bad", counterpart_id="fd:missing", league="美职")
    seed(session, [FD, API, bad], {1: [BINDING], 2: ["apif:瑞超:team:2"], 3: []})
    for evidence in (None, links.read_archive_training_claims(session)):
        assert links.verified_training_links(session, ["apif:1"], archive_claims=evidence) == [
            ("apif:1", "fd:1")
        ]
        with pytest.raises(CounterpartConflict, match="目标不存在"):
            links.verified_training_links(session, ["apif:bad"], archive_claims=evidence)


@pytest.mark.parametrize("path", ["export", "archive", "league"])
def test_reads_and_normalization_do_not_scale_with_links(session, monkeypatch, path):
    rows = []
    for n in range(200):
        when = START + timedelta(days=n)
        fd = replace(FD, match_id=f"fd:{n}", kickoff_utc=when)
        api = replace(API, match_id=f"apif:{n}", kickoff_utc=when, counterpart_id=fd.match_id)
        rows.extend([fd, api])
    seed(session, rows[:100], {1: [BINDING], 2: ["apif:瑞超:team:2"], 3: []})
    raw = session.connection().connection.driver_connection
    normalize = links.normalize_team
    calls = []

    def counted(value):
        calls.append(value)
        return normalize(value)

    monkeypatch.setattr(links, "normalize_team", counted)

    def measure(count):
        calls.clear()
        links._name_key.cache_clear()
        queries = []
        raw.set_trace_callback(queries.append)
        try:
            if path == "export":
                links.validate_apif_fd_links(raw)
            elif path == "archive":
                assert len(links.read_archive_training_claims(session)) == count
            else:
                ids = [f"apif:{i}" for i in range(count)]
                assert len(links.verified_training_links(session, ids)) == count
        finally:
            raw.set_trace_callback(None)
        return len([q for q in queries if q.startswith("SELECT")]), len(calls)

    small = measure(50)
    session.add_all(Match(**asdict(row)) for row in rows[100:])
    session.flush()
    assert measure(200) == small
    assert small == (2, 5)


def test_multiple_conflicts_preserve_each_readers_first_error(session):
    # Full-table validation sees the distant claim first. The training reader
    # has always taken the time window before querying the other pointers.
    distant = replace(FD, source="jc", match_id="jc:far", league="英超", counterpart_id="apif:1")
    nearby = replace(distant, match_id="jc:near", league="瑞超")
    seed(session, [distant, FD, API, nearby], {1: [BINDING], 2: ["apif:瑞超:team:2"], 3: []})
    db = session.connection().connection.driver_connection
    assert outcome(links.validate_apif_fd_links, db)[1][1] == ("jc:far",)
    expected = outcome(links.apif_candidate, session, session.get(Match, FD.match_id))[1]
    assert expected[1] == ("jc:near",)
    assert links.read_archive_training_claims(session) == (("apif:1", "fd:1", expected),)
