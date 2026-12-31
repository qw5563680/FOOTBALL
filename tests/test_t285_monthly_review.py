"""Monthly review pages: synthetic frozen forecasts and an in-memory GitHub, never a real one."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import responses

from test_digest_history import TODAY, render_version
from test_digest_notify import API, FIXTURE, NOW, ROOT, pinned
from test_digest_notify import actions as actions
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_t273_monthly import _books, _game
from zucai import digest_notify, github_api, monthly_review_notify
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.scoreboard import command, monthly, monthly_review
from zucai.scoreboard import monthly_review_render as render
from zucai.scoreboard.score import instant

AT = instant("2026-12-03T03:00:00Z")  # 11:00 in Beijing
START, END = render.NOTE_START, render.NOTE_END
REPOSITORY = "owner/repo"


def _grid(**cells):
    grid = [[0.0] * 8 for _ in range(8)]
    for cell, value in cells.items():
        grid[int(cell[1])][int(cell[2])] = value
    return grid


def _forecast(n, grid, **changes):
    row = dict(match_id=f"jc:{n}", batch_id="early", home=f"主{n}", away=f"客{n}")
    return row | dict(score_matrix=grid) | changes


def _prices(pool, *first, weight=2.0):
    """The named classes share the highest probability; every other class gets the rest."""
    values = {label: weight if label in first else 1.0 for label in BUCKETS[pool]}
    total = sum(values.values())
    return "2026-11-29T01:00:00+00:00", {label: v / total for label, v in values.items()}


def _pages(root, forecasts, prices=None, at=AT):
    monthly_review.update(root, forecasts, at, {} if prices is None else prices)
    folder = root / "scoreboard/monthly_review"
    return {path.stem: path.read_text() for path in folder.glob("*.md")}


def _flat(**changes):
    """One finished match in the form the renderer reads."""
    return (
        dict(
            kick="12-01 20:00",
            league="合成杯",
            home="甲队",
            away="乙队",
            hg=1,
            ag=1,
            actual="d",
            pick="h",
            p=0.45,
            P=dict(h=0.45, d=0.3, a=0.25),
            hit=False,
            fav="h",
            fp=0.6,
            qp=0.6,
            fhit=False,
        )
        | changes
    )


def test_scores_goals_and_halves_use_the_lottery_classes(tmp_path):
    # 1:1 is the likeliest single score, but 6:0 and 7:0 together make 胜其他 likelier.
    grid = _grid(p11=0.4, p60=0.3, p70=0.3)
    # First-half letters: draw and away tie at 0.4, so the draw comes first. 半全场 picks 负胜.
    half = dict(status="scored", actual="dh", probabilities=dict(ah=0.4, dh=0.2, dd=0.2, hd=0.2))
    half["probabilities"] |= {k: 0.0 for k in ("hh", "ha", "da", "ad", "aa")}
    game = _game(1, home_goals=6, away_goals=0, actual="h", half_full_time=half)
    hit, miss = (dict(model_hit=x, baseline_hit=False) for x in (True, False))
    score = dict(hit, top_five_hit=False)
    markets = [dict(record_id="1", score=score, total_goals=miss, half_full_time=miss)]
    _books(tmp_path, [game], markets)
    doc, matches = monthly.build(tmp_path, [_forecast(1, grid)], AT)
    prices = {
        "jc:1": dict(
            crs=_prices("crs", "胜其他"), ttg=_prices("ttg", "2", "6"), hafu=_prices("hafu", "da")
        )
    }
    [row] = monthly_review.rows(matches, {"1": markets[0]}, [_forecast(1, grid)], prices)["2026-12"]
    assert (row["score_pick"], row["score_actual"], row["score"]) == ("胜其他", "胜其他", True)
    assert (row["goals_pick"], row["goals_actual"], row["goals"]) == ("2", "6", False)
    assert (row["half_pick"], row["half"], row["hf_pick"], row["hf"]) == ("d", True, "ah", False)
    assert row["five"] is False and row["o_score"] is True
    assert row["o_goals"] is False  # Two goals and six goals tie; the first class counts.
    assert row["o_hf"] is False and row["o_half"] is True
    assert row["home"] == "主1" and row["fav"] is None and row["fhit"] is None


def test_quotes_are_the_last_ones_before_the_forecast_that_counts(tmp_path):
    database = tmp_path / "odds.db"
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE matches(match_id, source)")
        db.execute("CREATE TABLE odds(match_id, pool, line, selection, price, snapshot_utc)")
        db.execute("INSERT INTO matches VALUES('jc:1', 'jc')")
        for day, home in ((29, 2.0), (30, 1.5)):
            row = [("h", home, day), ("d", 4.0, day), ("a", 4.0, day)]
            sql = "INSERT INTO odds VALUES('jc:1','had',0,?,?,'2026-11-'||?||'T01:00:00Z')"
            db.executemany(sql, row)
        db.commit()
    # The ledger may list the later forecast first.
    games = [_game(1, record_id="later", generated_utc="2026-11-30T03:00:00Z"), _game(1)]
    assert monthly_review.quotes(database, games)["jc:1"]["had"][1]["h"] == pytest.approx(4 / 7)
    assert monthly_review.quotes(database, games[1:])["jc:1"]["had"][1]["h"] == pytest.approx(0.5)


def test_missing_markets_odds_and_names_stay_unknown(tmp_path):
    market = dict(record_id="1", score=dict(model_hit=True, baseline_hit=False))
    _books(tmp_path, [_game(1)], [market])
    doc, matches = monthly.build(tmp_path, [], AT)
    [row] = monthly_review.rows(matches, {"1": market}, [], {})["2026-12"]
    assert row["home"] == "主队" and row["score"] is True and "score_pick" not in row
    assert row.get("five") is None and row.get("hf") is None and row.get("o_score") is None
    page = _pages(tmp_path, [])["2026-12"]
    assert "这个月没有这样的比赛" in page and "## 四、比分" not in page
    assert "赔率最看好的，各是" not in page and "主队 0:0 客队" in page
    assert "只有 0 场有数" in page


def test_months_follow_the_monthly_record_and_only_the_running_one_has_a_stamp(tmp_path):
    rows = [
        _game(1, "2026-11-30T15:59:59Z"),
        _game(2, "2026-11-30T16:00:00Z"),
        _game(3, generated_utc="2026-11-28T03:00:00Z"),
        _game(3, record_id="later", batch_id="b"),
        _game(4, match_id="fd:4"),
        _game(5, validation_status="experimental_unadopted"),
    ]
    _books(tmp_path, rows)
    names = [_forecast(3, None), _forecast(3, None, batch_id="b", home="新队名")]
    pages = _pages(tmp_path, names)
    assert set(pages) == {"index", "2026-11", "2026-12"}
    december, november = pages["2026-12"], pages["2026-11"]
    assert "报了 2 场" in december and "报了 1 场" in november
    assert "新队名" in december and "主3" not in december
    assert "这个月还没过完，数到北京时间 2026-12-03 11:00。" in december
    assert "11:00" not in november and "没过完" not in november
    assert "数到北京时间 2026-12-03 11:00" in pages["index"]
    assert "[2026-12](2026-12.md)<br>没过完" in pages["index"]
    top = "[回到目录](index.md) ｜ 上一个：[2026 年 11 月](2026-11.md)\n"
    assert december.startswith("<!-- zucai-monthly-review:2026-12 -->\n" + top)
    assert "[回到目录](index.md) ｜ 下一个：[2026 年 12 月](2026-12.md)\n" in november
    assert "上个月 1 场中" in december and "上个月" not in november
    later = _pages(tmp_path, names, at=instant("2027-01-01T03:00:00Z"))
    assert later["2026-11"] == november  # A finished month changes only with its numbers.
    assert "数到北京时间" not in later["2026-12"]


def test_upsets_need_more_than_half_and_a_draw_counts():
    hot = [
        _flat(),
        _flat(fp=0.5, qp=0.5),
        _flat(actual="h", hg=2, fhit=True, hit=True),
        _flat(actual="a", ag=3, pick="a", hit=True, fp=0.71, home="丙队"),
    ]
    page = render.month_page("2026-12", hot, [], {}, ["2026-12"])
    assert "一边倒的 3 场，冷了 2 场" in page
    assert "2 场里，打平 1 场，热门直接输掉 1 场" in page
    assert "**我们猜中 1 场**：丙队 1:3 乙队（我们报客胜）。3 场里有 2 场" in page
    folded = page.split("这 2 场冷门")[1].split("</details>")[0]
    assert folded.index("丙队") < folded.index("甲队")  # The surest favourite first.
    assert "客胜 ✓" in folded


def test_small_groups_show_counts_only():
    nine = [_flat(hit=True, actual="h", hg=2, fhit=True) for _ in range(9)]
    page = render.month_page("2026-12", nine, [], {}, ["2026-12"])
    assert "不到 10 场的 1 个联赛" in page and page.count("| 合成杯 | 9 | 9 | — |") == 1
    ten = render.month_page("2026-12", [*nine, _flat()], [], {}, ["2026-12"])
    assert "| 合成杯 | 10 | 9 | **90%** |" in ten and "个联赛，点开看" not in ten
    index = render.index_page({"2026-12": nine}, "2026-12-03 11:00", "2026-12")
    assert "合成杯" not in index
    index = render.index_page({"2026-12": [*nine, _flat()]}, "2026-12-03 11:00", "2026-12")
    assert "合成杯" in index


def test_the_first_days_of_a_month_show_counts_only():
    def lines(rows):
        page = render.month_page("2026-12", rows, [], {}, ["2026-12"])
        top = next(line for line in page.split("\n") if line.startswith("**一句话**"))
        cold = next(line for line in page.split("\n") if line.startswith("- 一边倒的"))
        return page, top, cold

    won = _flat(hit=True, actual="h", hg=2, fhit=True)
    page, top, cold = lines([won, won, won, _flat()])
    assert "报了 4 场，胜平负猜中 3 场。" in top and "%" not in top
    assert "4 场，冷了 1 场。照赔率自己算" in cold and "%" not in cold
    assert "一边倒五场以上" not in page  # No league has enough: no empty table.
    page, top, cold = lines([won] * 9 + [_flat()])
    assert "猜中 9 场，命中率 **90%**" in top and "**爆冷率 10%**" in cold
    assert "一边倒五场以上" in page


def test_full_list_gives_way_when_the_page_is_too_long(monkeypatch):
    page = render.month_page("2026-12", [_flat()], [], {}, ["2026-12"])
    assert "1 场全在这里" in page and "../monthly/" not in page
    monkeypatch.setattr(render, "LIMIT", len(page) - 2)
    short = render.month_page("2026-12", [_flat()], [], {}, ["2026-12"])
    assert "全在这里" not in short and "(../monthly/2026-12.md)" in short
    assert START in short and "## 九、纸上记账" in short


def test_archive_order_does_not_change_the_pages():
    rows = [
        _flat(kick=f"12-0{n} 20:00", home=f"队{n}", score=True, score_pick="1:1") for n in (1, 2, 3)
    ]
    rows = [dict(r, score_actual="1:1", goals=True, goals_pick="2", goals_actual="2") for r in rows]
    at = datetime(2027, 1, 5, 11)
    pages = render.build({"2026-12": rows, "2027-01": []}, {"2026-12": {}}, at)
    assert pages == render.build({"2026-12": rows[::-1]}, {"2026-12": {}}, at)
    assert set(pages) == {"index", "2026-12"} and render.build({}, {}, at) == {}


def test_directory_has_one_line_per_year_and_months_link_to_their_neighbours():
    months = {m: [_flat()] for m in ("2026-11", "2026-12", "2027-01", "2027-02")}
    pages = render.build(months, dict.fromkeys(months, {}), datetime(2027, 2, 5, 11))
    this_year = "## 2027 年：[2 月](2027-02.md) ｜ [1 月](2027-01.md)\n\n"
    last_year = "## 2026 年：[12 月](2026-12.md) ｜ [11 月](2026-11.md)\n"
    assert this_year + last_year in pages["index"]
    nearby = "[回到目录](index.md) ｜ 上一个：[2026 年 12 月](2026-12.md) ｜ 下一个：[2027 年 2 月]"
    assert nearby in pages["2027-01"] and "2026-11" not in pages["2027-01"]


def test_any_failure_keeps_the_last_pages(tmp_path, monkeypatch, caplog):
    _books(tmp_path, [_game(1)])
    first = _pages(tmp_path, [_forecast(1, None)])
    monthly_review.update(tmp_path, [_forecast(1, None, home="改名")], AT, None)
    folder = tmp_path / "scoreboard/monthly_review"
    assert {path.stem: path.read_text() for path in folder.glob("*.md")} == first
    with monkeypatch.context() as patch:
        patch.setattr(render, "month_page", lambda *a: 1 / 0)
        assert _pages(tmp_path, [_forecast(1, None, home="改名")]) == first
    assert "每月复盘没写成" in caplog.text
    assert monthly_review.quotes(tmp_path / "missing.db", [_game(1)]) is None
    assert "没读到赔率" in caplog.text


def test_scoreboard_writes_pages_only_on_a_normal_run(scoreboard_archive, monkeypatch, caplog):
    folder = scoreboard_archive / "scoreboard/monthly_review"
    with monkeypatch.context() as patch:
        patch.setattr(monthly_review, "read_odds", lambda *a: 1 / 0)
        command.run(scoreboard_archive, as_of="2026-11-05T00:00:00Z")
        command.run(scoreboard_archive, replay_days=1)
    assert not folder.exists() and "没读到赔率" not in caplog.text  # A replay reads no odds.
    command.run(scoreboard_archive)
    assert (folder / "index.md").exists() and len(list(folder.glob("20*.md"))) >= 1
    kept = {path.name: path.read_bytes() for path in folder.iterdir()}
    monkeypatch.setattr(monthly_review, "read_odds", lambda *a: 1 / 0)
    assert command.run(scoreboard_archive)["bet_allowed"] is False
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == kept


class GitHub:
    """One in-memory repository that records every write."""

    root, owner = "/repos/owner/repo", "owner"

    def __init__(self, *issues, comments=(), broken=()):
        self.issues = {i["number"]: i for i in issues}
        self.comments = {c["id"]: c for c in comments}
        self.writes, self.pins, self.broken = [], [], broken

    def listing(self):
        return [dict(i) for i in self.issues.values()]

    def pages(self, path):
        assert path == f"{self.root}/issues/5/comments"
        return [dict(c) for c in self.comments.values()]

    def request(self, method, path, json=None):
        if method in self.broken:
            raise digest_notify.GitHubUnanswered("断线")
        if method != "GET":
            self.writes.append((method, path))
        if method == "POST":
            assert path == f"{self.root}/issues/5/comments"  # Never a new Issue.
            number = max(self.comments, default=70) + 1
            self.comments[number] = _comment(number, json["body"], "github-actions[bot]")
            return dict(self.comments[number])
        kind, number = path.rsplit("/", 2)[1:]
        item = (self.comments if kind == "comments" else self.issues)[int(number)]
        item.update(json or {})
        return dict(item)

    def pin_current(self, issue, previous):
        assert previous is None
        self.pins.append(issue["number"])


NOTE = f"{START}\n手写的话\n{END}"


def _issue(number, title, body=NOTE, **more):
    return dict(number=number, id=900 + number, title=title, body=body, node_id=f"N{number}") | more


def _comment(number, body, login="owner"):
    return dict(id=number, body=body, user=dict(login=login))


def _month(number, month, note=NOTE, login="owner"):
    return _comment(number, f"{render.marker(month)}\n{note}", login)


def _archive(root, *months):
    folder = root / "scoreboard/monthly_review"
    folder.mkdir(parents=True)
    links = " ".join(f"[{m}]({m}.md)" for m in months)
    (folder / "index.md").write_text(f"目录 {links}\n{START}\n{END}\n尾巴\n")
    for month in months:
        text = f"{render.marker(month)}\n[回到目录](index.md) {links}\n{START}\n{END}\n"
        (folder / f"{month}.md").write_text(text + f"[明细](../monthly/{month}.md)\n")
    (folder / "notes.md").write_text("不相干的文件")
    return root


SITE = "https://github.com/owner/repo"
OWNER_PAGE = monthly_review_notify.OWNER_TITLE


def test_every_month_is_one_comment_on_the_same_issue(tmp_path):
    archive = _archive(tmp_path, "2026-12", "2027-01")
    stranger = _month(60, "2027-01", login="somebody")
    # A comment that merely quotes a marker is not that month's comment.
    quoting = _comment(59, f"十二月那条开头是 {render.marker('2026-12')}")
    api = GitHub(
        _issue(5, render.TITLE),
        _issue(7, OWNER_PAGE),
        comments=[quoting, stranger, _month(61, "2026-12")],
    )
    monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert set(api.issues) == {5, 7} and set(api.comments) == {59, 60, 61, 62}
    assert api.comments[59] == quoting
    assert api.comments[60] == stranger  # Only the owner's and the program's comments count.
    december, january = api.comments[61]["body"], api.comments[62]["body"]
    assert NOTE in december and january.count(START) == 1
    assert f"[回到目录]({SITE}/issues/5#issue-905)" in december
    assert f"[2027-01]({SITE}/issues/5#issuecomment-62)" in december and ".md)" in december
    assert f"[明细]({SITE}/blob/data/football-feeds/scoreboard/monthly/2026-12.md)" in december
    assert december.startswith(render.marker("2026-12") + "\n")
    index = api.issues[5]["body"]
    assert f"[2026-12]({SITE}/issues/5#issuecomment-61)" in index and "尾巴" in index
    assert NOTE in index and "(2026-12.md)" not in index
    assert api.issues[7]["body"] == NOTE and api.pins == [5, 7]  # Pinned, never written.
    before = len(api.writes)
    for item in (*api.issues.values(), *api.comments.values()):
        # The web editor stores CRLF and drops the last newline.
        item["body"] = item["body"].rstrip().replace("\n", "\r\n")
    monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert len(api.writes) == before


def test_a_note_typed_after_the_listing_survives(tmp_path, monkeypatch):
    api = GitHub(_issue(5, render.TITLE), comments=[_month(61, "2026-12")])
    issues, comments = api.listing(), api.pages(f"{api.root}/issues/5/comments")
    fresh = f"{START}\n刚刚写的\n{END}"
    api.issues[5]["body"], api.comments[61] = fresh, _month(61, "2026-12", fresh)
    monkeypatch.setattr(api, "pages", lambda path: comments)
    monthly_review_notify.update(api, issues, _archive(tmp_path, "2026-12"), REPOSITORY)
    for item in (api.issues[5], api.comments[61]):
        assert "刚刚写的" in item["body"] and "手写的话" not in item["body"]


@pytest.mark.parametrize(
    "note", ["没有记号", START, f"{END}\n{START}", f"{START}{END}{START}{END}"]
)
def test_broken_markers_leave_that_part_alone(tmp_path, note, caplog):
    api = GitHub(_issue(5, render.TITLE), comments=[_month(61, "2026-12", note)])
    kept = api.comments[61]["body"]
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert api.comments[61]["body"] == kept and "目录" in api.issues[5]["body"]
    assert "每月复盘 2026-12 里手写那一段的记号不对" in caplog.text
    api = GitHub(_issue(5, render.TITLE, None), comments=[_month(61, "2026-12")])
    monthly_review_notify.update(api, api.listing(), tmp_path, REPOSITORY)
    assert api.issues[5]["body"] is None and "明细" in api.comments[61]["body"]


@pytest.mark.parametrize(
    "issues, comments",
    [
        ([_issue(7, OWNER_PAGE)], []),
        ([_issue(5, render.TITLE), _issue(9, render.TITLE)], []),
        ([_issue(5, render.TITLE, pull_request={})], []),
        ([_issue(5, f"{render.TITLE}（旧）")], []),
        ([_issue(5, render.TITLE)], [_month(61, "2026-12"), _month(62, "2026-12")]),
    ],
)
def test_missing_or_ambiguous_targets_write_nothing(tmp_path, issues, comments, caplog):
    api = GitHub(*issues, comments=comments)
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert api.writes == [] and api.pins == [] and "每月复盘" in caplog.text


def test_nothing_archived_means_no_request(tmp_path, caplog):
    api = SimpleNamespace()  # Any use would raise and be logged.
    monthly_review_notify.update(api, [_issue(5, render.TITLE)], tmp_path, REPOSITORY)
    assert caplog.text == ""


@pytest.mark.parametrize("broken", ["GET", "PATCH", "POST"])
def test_github_failures_are_only_logged(tmp_path, broken, caplog):
    api = GitHub(_issue(5, render.TITLE), broken=[broken])
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert "每月复盘没放上去，日报不受影响" in caplog.text


def _github(body, *issues):
    """Answers for one ordinary digest delivery, with real HTTP requests."""
    issue, stamp = FIXTURE["issue"], "2026-11-03T10:00:00Z"
    comment = {**FIXTURE["comment"], "created_at": stamp, "updated_at": stamp, "body": body}
    responses.get(ROOT + "/issues", json=[issue, *issues])
    responses.get(ROOT + "/issues/101/comments", json=[])
    responses.post(ROOT + "/issues/101/comments", json=comment, status=201)
    responses.patch(ROOT + "/issues/101", json=issue)
    responses.post(API + "/graphql", json=pinned([issue["node_id"], "N5"]))


def _review_calls():
    return [c.request for c in responses.calls if "/issues/5" in c.request.url]


@pytest.mark.parametrize("status", [200, 403, 502])
@responses.activate
def test_digest_is_delivered_whatever_happens_to_the_review(actions, tmp_path, monkeypatch, status):
    # No requests left for half an hour. The digest would wait for them, this page must not.
    reset = int(time.time()) + 1800
    quota = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
    monkeypatch.setenv("ZUCAI_GITHUB_DEADLINE", str(reset + 1800))
    monkeypatch.setattr(github_api.time, "sleep", lambda _: pytest.fail("不该等"))
    archive = _archive(tmp_path)
    _version, body = render_version(archive / "daily", "review")
    _github(body, _issue(5, render.TITLE))
    responses.get(ROOT + "/issues/5/comments", json=[])
    headers = quota if status == 403 else None
    responses.get(ROOT + "/issues/5", json=_issue(5, render.TITLE), status=status, headers=headers)
    responses.patch(ROOT + "/issues/5", json=_issue(5, render.TITLE))
    result = digest_notify.publish(
        body, FIXTURE["repository"], now=NOW, history_root=archive / "daily"
    )
    assert result == (FIXTURE["issue"]["number"], FIXTURE["comment"]["id"])
    calls = _review_calls()
    assert [c.method for c in calls] == ["GET", "GET", "PATCH"][: 3 if status == 200 else 2]
    if status == 200:
        assert "手写的话" in json.loads(calls[2].body)["body"]


@responses.activate
def test_old_reports_never_touch_the_review(actions, tmp_path):
    archive = _archive(tmp_path)
    version, body = render_version(archive / "daily", "old")
    _github(body, _issue(5, render.TITLE))
    digest_notify.redeliver(
        archive / "daily", TODAY, version["version_id"], FIXTURE["repository"], now=NOW
    )
    assert _review_calls() == []


@responses.activate
def test_a_new_month_links_both_pages(actions):
    issues = [_issue(5, render.TITLE), _issue(7, OWNER_PAGE)]
    responses.get(ROOT + "/issues", json=issues)
    responses.post(ROOT + "/issues", json=FIXTURE["issue"], status=201)
    responses.post(API + "/graphql", json=pinned([FIXTURE["issue"]["node_id"]]))
    responses.get(ROOT + "/issues/101/comments", json=[])
    responses.post(ROOT + "/issues/101/comments", json=FIXTURE["comment"], status=201)
    responses.patch(ROOT + "/issues/101", json=FIXTURE["issue"])
    body = "非购买建议 · BET 禁用\n<!-- zucai-daily:2026-11-03 -->\n摘要\n"
    digest_notify.publish(body, FIXTURE["repository"], now=datetime(2026, 11, 3, 10, tzinfo=UTC))
    [created] = [
        json.loads(c.request.body)["body"]
        for c in responses.calls
        if c.request.method == "POST" and c.request.url.endswith("/issues")
    ]
    site = f"https://github.com/{FIXTURE['repository']}/issues"
    assert created.endswith(
        f"查看通知。\n\n- 项目进度：[给所有者看的一页]({site}/7)"
        f"\n- 命中率、爆冷、每个联赛：[每月复盘]({site}/5)"
    )
    assert monthly_review_notify.links([], REPOSITORY) == ""
    twice = [_issue(5, render.TITLE), _issue(6, render.TITLE)]
    assert monthly_review_notify.links(twice, REPOSITORY) == ""


def test_previous_month_with_few_favourites_omits_the_percentage():
    for n, suffix in ((9, "场）"), (10, "场，100%）")):
        page = render.month_page("2026-12", [_flat()], [_flat()] * n, {}, ["2026-12"])
        assert f"（上个月 {n} 场冷 {n} {suffix}" in page


@pytest.mark.parametrize("pool", ["score", "total_goals"])
def test_one_saved_market_does_not_require_another(tmp_path, pool):
    market = {"record_id": "1", pool: {"model_hit": True, "baseline_hit": False}}
    _books(tmp_path, [_game(1)], [market])
    page = _pages(tmp_path, [_forecast(1, _grid(p00=1.0))])["2026-12"]
    assert ("## 四、比分" in page) == (pool == "score")
    assert ("| 总进球 | 我们报了 |" in page) == (pool == "total_goals")


def test_scored_half_has_its_own_denominator(tmp_path):
    probs = dict.fromkeys(BUCKETS["hafu"], 0.0)
    probs.update(hh=0.4, hd=0.1, dd=0.5)
    half = dict(status="scored", actual="hd", probabilities=probs)
    _books(tmp_path, [_game(1, half_full_time=half)])
    page = _pages(tmp_path, [])["2026-12"]
    assert "| 上半场胜平负 | 1 | 1 |" in page
    assert "| 半全场 | 1 |" not in page
    assert "半全场只有 0 场有数" in page


def test_sixty_thousand_is_the_limit_including_the_last_newline():
    assert render.LIMIT == 60_000
    page = render.month_page("2026-12", [_flat(fp=0.5)], [], {}, ["2026-12"])
    room = 60_000 - len(page)

    # The long name appears only in section ten when there is no upset.
    def padded(n):
        return render.month_page(
            "2026-12", [_flat(fp=0.5, home="甲队" + "长" * n)], [], {}, ["2026-12"]
        )

    assert len(padded(room)) == 60_000
    assert "(../monthly/2026-12.md)" in padded(room + 1)


def test_preserve_note_and_skip_already_updated_pages_on_reread(tmp_path, monkeypatch):
    archive = _archive(tmp_path, "2026-12")
    note = f"{START}\r\n手写的话  \r\n第二行\r\n{END}"
    api = GitHub(_issue(5, render.TITLE, note), comments=[_month(61, "2026-12", note)])
    issues, comments = api.listing(), api.pages(f"{api.root}/issues/5/comments")
    monthly_review_notify.update(api, issues, archive, REPOSITORY)
    assert all(note in item["body"] for item in (api.issues[5], api.comments[61]))
    api.writes.clear()
    monkeypatch.setattr(api, "pages", lambda path: comments)
    monthly_review_notify.update(api, issues, archive, REPOSITORY)
    assert api.writes == []


def test_monthly_files_cannot_be_links(tmp_path, caplog):
    archive = _archive(tmp_path, "2026-12")
    page = archive / "scoreboard/monthly_review/2026-12.md"
    page.symlink_to(page.rename(tmp_path / "private.md"))
    api = GitHub(_issue(5, render.TITLE))
    monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert not api.writes and not api.pins and "每月复盘没放上去" in caplog.text


def test_month_marker_removed_since_listing_is_not_overwritten(tmp_path, monkeypatch):
    api = GitHub(_issue(5, render.TITLE), comments=[_month(61, "2026-12")])
    stale = api.pages(f"{api.root}/issues/5/comments")
    api.comments[61]["body"] = NOTE
    monkeypatch.setattr(api, "pages", lambda path: stale)
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert api.comments[61]["body"] == NOTE
    assert "目录" in api.issues[5]["body"]


def test_wrong_archived_marker_never_creates_unfindable_comments(tmp_path, caplog):
    archive = _archive(tmp_path, "2026-12")
    page = archive / "scoreboard/monthly_review/2026-12.md"
    page.write_text(render.marker("2027-01") + "\n" + NOTE)
    api = GitHub(_issue(5, render.TITLE))
    for _ in range(2):
        monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert not api.writes and "每月复盘" in caplog.text
