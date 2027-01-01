"""T263-3. Who referees a match: offline copies of schedule pages and of their packages."""

import csv
import hashlib
import io
import json
import re
import signal
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import pytest
import requests
import responses

import test_apif_ingest as apif
from test_apif_ingest import db as db
from test_t217_shootout_packages import package_clock as package_clock
from zucai import cloud_feeds, referee_backfill
from zucai.db import session_scope
from zucai.match_rounds import write_csv
from zucai.referee_backfill import SOURCES, backfill_referees
from zucai.referees import FILES, read_referees, record_referees, store_referees
from zucai.shootout_backfill import PACKAGE_FIELDS
from zucai.shootout_sources import PACKAGES
from zucai.sources.api_football import API
from zucai.sources.apif_command import fetch_apif
from zucai.sources.base import RawStore

ROOT = Path(__file__).resolve().parents[1]
AUDIT = Path("state/audit")
TAG = "stats-raw-202612-9"
KICKOFF = datetime(2026, 10, 10, 14, tzinfo=UTC)
SEEN = datetime(2026, 10, 12, 10, tzinfo=UTC)
CLOCK = "2026-10-12T10:00:00.000000Z"


def row(number, referee, *, at=KICKOFF, league=98):
    return dict(
        fixture=dict(id=number, referee=referee, timestamp=int(at.timestamp())),
        league=dict(id=league),
    )


def page(*rows):
    body = json.dumps(dict(response=rows)).encode()
    return body, hashlib.sha256(body).hexdigest()


def meta(sha, at=SEEN):
    return json.dumps(dict(fetched_at_utc=at.isoformat(), sha256=sha))


def package(files, at=SEEN):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as zipped:
        for name, (body, sha) in files.items():
            zipped.writestr(name, body)
            zipped.writestr(name + ".meta.json", meta(sha, at))
    return stream.getvalue()


class Store:
    def __init__(self, items):
        self.items, self.calls, self.late = items, [], set()

    def public(self, tag, name, dest):
        assert tag == TAG
        self.calls.append(name)
        if name in self.late:
            raise requests.Timeout
        dest.write_bytes(self.items[name])


def lines(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def names(folder=AUDIT):
    return {number: [name for _, name in seen] for number, seen in read_referees(folder).items()}


def remember(*, index=(), rounds=(), listed=()):
    """What the database and the shoot-out scan already know about pages kept in packages."""
    with sqlite3.connect("fixtures.db") as db:
        for number, (place, sha) in enumerate(index, 1):
            entry = dict(
                provider_fixture_id=str(number),
                provider="apif",
                endpoint="fixtures",
                match_id=f"fd:{number}",
                league="日职",
                provider_league_id=98,
                season=2026,
                kickoff_utc=CLOCK,
                home_provider_id=1,
                away_provider_id=2,
                home_team_id=1,
                away_team_id=2,
                captured_utc=CLOCK,
                availability_basis="backfilled",
                raw_sha256=sha,
                raw_location=place,
                parser_version="1",
                evidence="{}",
                version=1,
            )
            columns, marks = ",".join(entry), ",".join(f":{name}" for name in entry)
            db.execute(f"INSERT INTO apif_fixture_index ({columns}) VALUES ({marks})", entry)
        for number, sha in enumerate(rounds, 1):
            db.execute(
                "INSERT INTO match_rounds (match_id,provider,provider_match_id,round_label,via,"
                "captured_utc,origin_sha256) VALUES (?,'apif',?,'Round 1','own_row',?,?)",
                (f"apif:{number}", f"apif:{number}", CLOCK, sha),
            )
    if listed:
        blank = dict.fromkeys(PACKAGE_FIELDS, "")
        rows = [
            blank | dict(tag=TAG, package=name, path=member, sha256=sha, provider=(*who, "apif")[0])
            for name, member, sha, *who in listed
        ]
        write_csv(Path(PACKAGES), PACKAGE_FIELDS, rows)


def catalogue(name, body, sha, *, at=SEEN, sidecar=True):
    path = Path(f"state/catalogue/9-1/backfill/api-football/2026-10-12/fixtures_{name}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    if sidecar:
        path.with_name(path.name + ".meta.json").write_text(meta(sha, at), "utf-8")
    return path


def test_the_daily_page_says_who_referees_and_when_it_was_known(tmp_path):
    samples = ROOT / "data/fixtures/t10"
    day = "2024-09-16"

    def fetch(captured, *written):
        document = json.loads((samples / "synthetic_season.json").read_bytes())
        games = document["response"][2:5]
        for game, name in zip(games, written, strict=True):
            game["fixture"]["referee"] = name
            game["fixture"]["status"]["short"] = "NS"
            empty = dict(home=None, away=None)
            game["goals"] = empty
            game["score"] = dict.fromkeys(game["score"], empty)
        # The day's page also shows the leagues we import from elsewhere, and all the others.
        for number, (league, name) in enumerate(elsewhere.items(), 990001):
            game = json.loads(json.dumps(games[0]))
            game["fixture"].update(id=number, referee=name)
            game["league"]["id"] = league
            games.append(game)
        document.update(results=len(games), response=games, parameters={"date": day})
        file = RawStore(tmp_path / "raw").save(
            "api-football",
            "fixtures",
            json.dumps(document).encode(),
            "json",
            captured_at=captured,
            url=f"{API}/fixtures?date={day}",
            status_code=200,
        )
        fetch_apif(
            date=day,
            raw_file=file,
            db=tmp_path / "zucai.db",
            aliases_path=samples / "synthetic_aliases.json",
            audit_dir=tmp_path / AUDIT,
            quota_path=tmp_path / "quota.json",
        )

    early, late = (datetime(2024, 9, n, 1, tzinfo=UTC) for n in (15, 17))
    elsewhere = {}
    fetch(early, None, "  R.   Jones ", "  ")
    [(number, seen)] = read_referees(tmp_path / AUDIT).items()
    assert seen == (("2024-09-15T01:00:00.000000Z", "R. Jones"),)
    elsewhere = {39: "M. Oliver", 2: "S. Marciniak", 40: None, 99999: "nobody we follow"}
    fetch(late, "A. Taylor", "Rob Jones, England", None)
    after = read_referees(tmp_path / AUDIT)
    assert after[number] == (*seen, ("2024-09-17T01:00:00.000000Z", "Rob Jones, England"))
    assert sorted(names(tmp_path / AUDIT).values()) == [
        ["A. Taylor"],
        ["M. Oliver"],
        ["R. Jones", "Rob Jones, England"],
        ["S. Marciniak"],
    ]
    assert after[990001] == (("2024-09-17T01:00:00.000000Z", "M. Oliver"),)
    assert [path.name for path in (tmp_path / AUDIT).glob("apif_referee*")] == [
        "apif_referees_sep.csv"
    ]


def test_a_spelling_is_kept_with_the_first_time_it_was_seen(tmp_path):
    def add(name, hours, kickoff=KICKOFF, number=7):
        seen = (SEEN + timedelta(hours=hours)).astimezone(cloud_feeds.BEIJING)
        return store_referees(tmp_path, [(kickoff, number, name, seen)])

    assert (add("A", 0, number=6), add("A", 0), add("B", 5), add("B", 6)) == (1, 1, 1, 0)
    before = (tmp_path / "apif_referees_oct.csv").read_bytes()
    assert add("A", 1) == 0 and (tmp_path / "apif_referees_oct.csv").read_bytes() == before
    # A page read late moves the first sighting back. It never adds a second one.
    assert add("B", 4) == 1
    assert read_referees(tmp_path)[7] == (
        ("2026-10-12T10:00:00.000000Z", "A"),
        ("2026-10-12T14:00:00.000000Z", "B"),
    )
    # Put off to November: rows in both files, one history.
    put_off = KICKOFF + timedelta(days=30)
    assert (add("B", 48, put_off), add("C", 72, put_off)) == (1, 1)
    assert names(tmp_path) == {6: ["A"], 7: ["A", "B", "C"]}
    assert len(lines(tmp_path / "apif_referees_nov.csv")) == 2
    # The month is the one of the kickoff in UTC, wherever the clock of the page stands.
    add("D", 0, datetime(2026, 12, 1, 7, tzinfo=cloud_feeds.BEIJING), 8)
    assert names(tmp_path)[8] == ["D"] and len(lines(tmp_path / "apif_referees_nov.csv")) == 3


def test_a_file_that_cannot_be_read_costs_the_names_and_nothing_else(tmp_path, caplog):
    path = tmp_path / "apif_referees_oct.csv"
    path.write_bytes(b"unexpected\n")
    record_referees(tmp_path, page(row(1, "A"))[0], SEEN)
    assert path.read_bytes() == b"unexpected\n" and caplog.text.count("没记下") == 1
    record_referees(tmp_path, b"{", SEEN)
    assert caplog.text.count("没记下") == 2


def test_every_stored_page_is_read_once(db, caplog):
    season, daily, detail, late, other = (
        page(row(1, "A"), row(2, None), row(3, "Z", league=99999)),
        page(row(1, "A, Japan"), row(4, " C  D ")),
        page(row(5, "E", at=KICKOFF + timedelta(days=60))),
        page(row(7, "F")),
        page(row(6, "written on a later page"), row(1, "A, Japan")),
    )
    catalogue("season", *season)
    catalogue("bare", *page(row(8, "no clock")), sidecar=False)
    catalogue("swapped", page(row(9, "not what was fetched"))[0], season[1])
    catalogue("broken", b"{", hashlib.sha256(b"{").hexdigest())
    store = Store(
        {
            "stats-raw-1.zip": package({"a/one.json": detail, "a/late.json": late}),
            "stats-raw-2.zip": package(
                {"raw/day.json": daily, "raw/other.json": other}, SEEN + timedelta(days=1)
            ),
            "stats-raw-3.zip": package({"raw/other.json": other}),
        }
    )
    remember(
        index=[
            (f"release:{TAG}/stats-raw-1.zip#a/one.json", detail[1]),
            (f"release:{TAG}/stats-raw-1.zip#a/late.json", late[1]),
            ("state/catalogue/9-1/backfill/api-football/old.json", "f" * 64),
        ],
        rounds=[season[1], daily[1]],
        listed=[
            ("stats-raw-2.zip", "raw/day.json", daily[1]),
            ("stats-raw-2.zip", "raw/other.json", other[1]),
            ("stats-raw-3.zip", "raw/other.json", other[1]),
            ("fdorg.zip", "football-data/day.json", "e" * 64, "fdorg"),
        ],
    )
    # Every other job reads the archive only. The next daily run goes on with the packages.
    assert backfill_referees("fixtures.db") == dict(pages=4, named=1, added=1)
    catalogue("late", *late)
    assert backfill_referees("fixtures.db", store=store) == dict(pages=4, named=6, added=5)
    assert store.calls == ["stats-raw-1.zip", "stats-raw-2.zip"] and not caplog.text
    assert names() == {
        1: ["A", "A, Japan"],
        4: ["C D"],
        5: ["E"],
        6: ["written on a later page"],
        7: ["F"],
    }
    assert read_referees(AUDIT)[1][0] == (CLOCK, "A")
    reports = {r["path"].rsplit("/", 1)[1]: r for r in lines(Path(SOURCES))}
    counts = ("fixtures", "inserted", "skipped", "reasons")
    assert {name: tuple(r[k] for k in counts) for name, r in reports.items()} == {
        "fixtures_bare.json": ("0", "0", "1", '{"采集记录不全": 1}'),
        "fixtures_swapped.json": ("0", "0", "1", '{"采集记录不全": 1}'),
        "fixtures_broken.json": ("0", "0", "0", '{"读不开": 1}'),
        "fixtures_season.json": ("2", "1", "1", '{"没写裁判": 1}'),
        "fixtures_late.json": ("1", "1", "0", "{}"),
        "one.json": ("1", "1", "0", "{}"),
        "day.json": ("2", "2", "0", "{}"),
        "other.json": ("2", "2", "0", "{}"),
    }
    kept = {path: path.read_bytes() for path in AUDIT.glob("apif_referee*")}
    assert backfill_referees("fixtures.db", store=store) == dict(pages=0, named=0, added=0)
    assert len(store.calls) == 2 and {p: p.read_bytes() for p in kept} == kept


def test_a_page_of_a_competition_registered_later_is_read_again(db, monkeypatch):
    cup, junk = page(row(1, "A", league=99999)), page(row(2, "B", league=99998))
    pages = cup, junk, (b"{", hashlib.sha256(b"{").hexdigest())
    files = {f"{n}.json": body for n, body in enumerate(pages)}
    store = Store({"stats-raw-1.zip": package(files)})
    remember(listed=[("stats-raw-1.zip", name, body[1]) for name, body in files.items()])
    done = [backfill_referees("fixtures.db", store=store) for _ in range(2)]
    assert [d["pages"] for d in done] == [3, 0] and names() == {}
    leagues = referee_backfill.provider_config("apif") | {"99999": {}}
    monkeypatch.setattr(referee_backfill, "provider_config", lambda provider: leagues)
    # Registered, but nothing imported from the page yet; then the import; then never again.
    assert backfill_referees("fixtures.db", store=store)["pages"] == 0
    remember(rounds=[cup[1], pages[2][1]])
    assert backfill_referees("fixtures.db", store=store) == dict(pages=1, named=1, added=1)
    assert backfill_referees("fixtures.db", store=store)["pages"] == 0 and names() == {1: ["A"]}
    assert len(store.calls) == 2


@pytest.mark.parametrize("body", ["another", "right"])
def test_a_package_that_does_not_come_or_does_not_match_is_asked_again(db, caplog, body):
    good, wrong, last = (page(row(n, name)) for n, name in ((1, "A"), (2, "B"), (3, "C")))
    # Either the page or its own note does not carry the hash that was written down.
    mixed = (good[0], wrong[1]) if body == "another" else (wrong[0], good[1])
    store = Store(
        {
            "stats-raw-1.zip": package({"p.json": good}),
            "stats-raw-2.zip": package({"p.json": mixed}),
            "stats-raw-3.zip": package({"p.json": last}),
        }
    )
    places = [f"release:{TAG}/stats-raw-{n}.zip#p.json" for n in (1, 2, 3)]
    remember(index=list(zip(places, (good[1], wrong[1], last[1]), strict=True)))
    store.late = {"stats-raw-1.zip"}
    assert backfill_referees("fixtures.db", store=store)["pages"] == 1 and names() == {3: ["C"]}
    for name, reason in (("stats-raw-1.zip", "Timeout"), ("stats-raw-2.zip", "ValueError")):
        assert f"{name}，下班再读（{reason}）" in caplog.text
    store.late, store.items["stats-raw-2.zip"] = set(), package({"p.json": wrong})
    assert backfill_referees("fixtures.db", store=store)["pages"] == 2
    assert names() == {1: ["A"], 2: ["B"], 3: ["C"]}
    assert store.calls == [f"stats-raw-{n}.zip" for n in (1, 2, 3, 1, 2)]


@pytest.mark.parametrize(
    "case,read,clock",
    [("one package", {0: ["A"], 2: ["C"]}, 100), ("all", {0: ["A"]}, 65), ("no timer", {}, 0)],
)
def test_the_downloads_have_a_time_limit(db, monkeypatch, package_clock, caplog, case, read, clock):
    pages = [page(row(n, "ABC"[n])) for n in range(3)]
    store = Store({f"stats-raw-{n}.zip": package({"p.json": p}) for n, p in enumerate(pages)})
    remember(index=[(f"release:{TAG}/stats-raw-{n}.zip#p.json", p[1]) for n, p in enumerate(pages)])
    public, handler = store.public, signal.getsignal(signal.SIGALRM)

    def slow(tag, name, dest):
        package_clock.advance(20)
        if name == "stats-raw-1.zip":
            for _ in range(400):
                package_clock.advance()
            pytest.fail("the alarm must end this download")
        public(tag, name, dest)

    with monkeypatch.context() as patch:
        patch.setattr(referee_backfill, "monotonic", lambda: package_clock.now)
        patch.setattr(store, "public", slow)
        if case == "all":
            patch.setattr(referee_backfill, "ALL_SECONDS", 65)
        if case == "no timer":
            patch.setattr(signal, "getitimer", lambda which: (30, 0))
        assert backfill_referees("fixtures.db", store=store)["pages"] == len(read)
    assert names() == read and package_clock.now == clock and package_clock.alarm is None
    assert signal.getsignal(signal.SIGALRM) == handler
    assert caplog.text.count("下班再读") == 1
    assert backfill_referees("fixtures.db", store=store)["pages"] == 3 - len(read)
    assert names() == {0: ["A"], 1: ["B"], 2: ["C"]}


def test_nothing_that_goes_wrong_here_stops_the_day(db, caplog):
    catalogue("season", *page(row(1, "A")))
    AUDIT.mkdir(parents=True, exist_ok=True)
    Path(SOURCES).write_bytes(b"unexpected\n")
    assert backfill_referees("fixtures.db") is None
    assert "没做完" in caplog.text and Path(SOURCES).read_bytes() == b"unexpected\n"


def test_the_archive_carries_the_names_and_an_older_one_clears_them(db):
    day = date(2026, 10, 12)
    cloud_feeds.export_feeds(Path("fixtures.db"), Path("old"), day, "before")
    everything = [
        (datetime(2026, month, 5, tzinfo=UTC), month, f"R{month}", SEEN) for month in range(1, 13)
    ]
    assert store_referees(AUDIT, everything) == 12
    catalogue("season", *page(row(20, "S")))
    backfill_referees("fixtures.db")
    files = [*(f"state/audit/{name}" for name in FILES), SOURCES]
    # The program that is replaced takes the same names: it only needs to carry them.
    assert all(re.fullmatch(cloud_feeds.STATE_FILE, name) for name in files)
    cloud_feeds.export_feeds(Path("fixtures.db"), Path("new"), day, "after")
    target = Path("restored/data/zucai.db")
    kept = cloud_feeds.restore_feeds(Path("new"), target)["files"]
    assert set(files) <= set(kept)
    assert read_referees(target.parent / AUDIT) == read_referees(AUDIT)
    assert backfill_referees(target, known=kept)["pages"] == 0
    cloud_feeds.restore_feeds(Path("old"), target)
    assert not [name for name in files if (target.parent / name).exists()]


def test_the_daily_command_reads_the_packages_with_the_public_store(db, tmp_path, monkeypatch):
    daily = page(row(1, "A"))
    member = "api-football/2026-10-12/fixtures_1.json"
    with session_scope(db) as session:
        apif.seed(session, "apif:1")
    remember(rounds=[daily[1]])
    archive, work = tmp_path / "archive", tmp_path / "work"
    cloud_feeds.export_feeds(Path("fixtures.db"), archive, SEEN.date(), "before")
    work.mkdir()
    monkeypatch.chdir(work)
    settings = dict(
        ZUCAI_DB=str(work / "data/zucai.db"),
        GITHUB_ACTIONS="true",
        GITHUB_JOB="apis",
        GITHUB_REPOSITORY="offline/football",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
    )
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    report = dict(
        status="complete", inserted=0, linked_existing=0, requests=0, rejected_rows=0, errors=[]
    )
    monkeypatch.setattr("zucai.cloud_apis.collect_apis", lambda *a, **k: {"apif": report.copy()})
    monkeypatch.setattr(
        "sys.argv", ["cloud_feeds", "apis", "--archive", str(archive), "--run-id", "offline"]
    )
    data = package({member: daily})
    asset = dict(
        name="stats-raw-1.zip", size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest()
    )
    with responses.RequestsMock() as http:
        http.get(
            "https://api.github.com/repos/offline/football/releases",
            json=[dict(tag_name=TAG, assets=[asset])],
        )
        url = f"https://github.com/offline/football/releases/download/{TAG}/stats-raw-1.zip"
        http.get(url, body=data)
        cloud_feeds.main()
        assert [call.request.url for call in http.calls].count(url) == 2
    assert "state/audit/apif_referees_oct.csv" in cloud_feeds.archive_info(archive)["files"]
    assert names(archive / AUDIT) == {1: ["A"]}


def test_catalogue_content_is_revisited_only_once_after_import(db, monkeypatch):
    cup = page(row(1, "A", league=99999))
    catalogue("cup", *cup)
    # Same bytes at a different capture time are separate archived observations.
    catalogue("copy", *cup, at=SEEN + timedelta(days=1))
    catalogue("corrupt", *page(row(2, "B", league=99999)), sidecar=False)
    invalid = b'{"response": {}}'
    catalogue("invalid", invalid, hashlib.sha256(invalid).hexdigest())
    assert backfill_referees("fixtures.db") == dict(pages=4, named=0, added=0)
    assert json.loads(
        next(r["reasons"] for r in lines(Path(SOURCES)) if "invalid" in r["path"])
    ) == {"读不开": 1}
    leagues = referee_backfill.provider_config("apif") | {"99999": {}}
    monkeypatch.setattr(referee_backfill, "provider_config", lambda provider: leagues)
    assert backfill_referees("fixtures.db")["pages"] == 0
    remember(rounds=[cup[1]])
    assert backfill_referees("fixtures.db") == dict(pages=2, named=2, added=1)
    assert read_referees(AUDIT)[1] == ((CLOCK, "A"),)
    assert backfill_referees("fixtures.db")["pages"] == 0


def test_listed_package_must_match_even_if_the_page_is_unchanged(db):
    game = page(row(1, "A"))
    name = "stats-raw-1.zip"
    remember(listed=[(name, "p.json", game[1])])
    correct = package({"p.json": game})
    [entry] = lines(Path(PACKAGES))
    entry["package_sha256"] = hashlib.sha256(correct).hexdigest()
    write_csv(Path(PACKAGES), PACKAGE_FIELDS, [entry])
    # The fixture bytes are identical, but the capture clock in the ZIP is different.
    store = Store({name: package({"p.json": game}, SEEN - timedelta(days=2))})
    assert backfill_referees("fixtures.db", store=store)["pages"] == 0
    assert not names()
    store.items[name] = correct
    assert backfill_referees("fixtures.db", store=store)["pages"] == 1
    assert read_referees(AUDIT)[1] == ((CLOCK, "A"),)


@pytest.mark.parametrize("problem", ["naive", "truncated"])
def test_a_bad_package_does_not_lose_the_others(db, monkeypatch, problem):
    one, two = page(row(1, "A")), page(row(2, "B"))
    first, second = "stats-raw-1.zip", "stats-raw-2.zip"
    remember(listed=[(first, "a.json", one[1]), (second, "b.json", two[1])])
    store = Store(
        {
            first: package({"a.json": one}, SEEN.replace(tzinfo=None)),
            second: package({"b.json": two}),
        }
    )
    public = store.public

    def incomplete(tag, name, dest):
        if name == first:
            raise EOFError
        public(tag, name, dest)

    if problem == "truncated":
        monkeypatch.setattr(store, "public", incomplete)
    assert backfill_referees("fixtures.db", store=store)["pages"] == 1
    assert names() == {2: ["B"]}
    monkeypatch.setattr(store, "public", public)
    store.items[first] = package({"a.json": one})
    assert backfill_referees("fixtures.db", store=store)["pages"] == 1
    assert names() == {1: ["A"], 2: ["B"]}


def test_different_names_captured_in_the_same_microsecond_are_not_overwritten(tmp_path):
    for name in ("A", "B", "A"):
        record_referees(tmp_path, page(row(1, name))[0], SEEN)
    assert read_referees(tmp_path)[1] == ((CLOCK, "A"), (CLOCK, "B"))
    assert len(lines(tmp_path / "apif_referees_oct.csv")) == 2
