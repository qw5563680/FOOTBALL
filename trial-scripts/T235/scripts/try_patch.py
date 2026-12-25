"""T235 写单时试改法：在主干 53f5a4e0 的一份副本上把 5 处各改一遍，只为了看改法行不行、哪些老测试要跟着改。
不是交付的代码；Codex 照任务单自己写。用法：try_patch.py <副本根目录（里面有 src/）>
"""

import sys
from pathlib import Path

root = Path(sys.argv[1])


def patch(name, pairs):
    path = root / name
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, (name, old[:50], text.count(old))
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")
    print("改了", name, len(pairs), "处")


# C52：比分写法
# C51：不一致的隔 24 小时重读、最多 3 次；报告看每期最后一行
patch(
    "src/zucai/sfc_draws.py",
    [
        ('parsed = re.fullmatch(r"(\\d+):(\\d+)", score)', 'parsed = re.fullmatch(r"(\\d+)[:：-](\\d+)", score)'),
        (
            'REQUEST_SECONDS = 20\n',
            'REQUEST_SECONDS = 20\nRECHECK_AFTER = timedelta(hours=24)\nRECHECK_LIMIT = 3\n',
        ),
        (
            'def _check(archive, net, now):\n'
            '    site = archive.state["check"]\n'
            '    if _paused(site, now):\n'
            '        return\n'
            '    done = {r["issue_no"] for r in _lines(archive.folder / "draws-check.jsonl")}\n',
            'def _check_rows(archive):\n'
            '    """Latest 500 check per draw and how many times each draw was read."""\n'
            '    latest, reads = {}, Counter()\n'
            '    for row in _lines(archive.folder / "draws-check.jsonl"):\n'
            '        latest[row["issue_no"]] = row\n'
            '        reads[row["issue_no"]] += 1\n'
            '    return latest, reads\n'
            '\n'
            '\n'
            'def _differs(row):\n'
            '    return any(v["status"] == "不一致" for v in row["fields"].values())\n'
            '\n'
            '\n'
            'def _check(archive, net, now):\n'
            '    site = archive.state["check"]\n'
            '    if _paused(site, now):\n'
            '        return\n'
            '    latest, reads = _check_rows(archive)\n'
            '    again = sorted(\n'
            '        k\n'
            '        for k, row in latest.items()\n'
            '        if k in archive.rows\n'
            '        and _differs(row)\n'
            '        and reads[k] <= RECHECK_LIMIT\n'
            '        and now - datetime.fromisoformat(row["captured_at_utc"]) >= RECHECK_AFTER\n'
            '    )\n'
            '    done = set(latest) - set(again)\n',
        ),
        (
            '    queue = site["queue"] = [k for k in dict.fromkeys(site["queue"] + samples) if k not in done]\n',
            '    queue = site["queue"] = [\n'
            '        k for k in dict.fromkeys(site["queue"] + samples + again) if k not in done\n'
            '    ]\n',
        ),
        (
            '    checks = _lines(data.folder / "draws-check.jsonl")\n'
            '    differences = {}\n'
            '    for row in checks:\n'
            '        bad = {key: value for key, value in row["fields"].items() if value["status"] == "不一致"}\n'
            '        if bad:\n'
            '            differences[row["issue_no"]] = bad\n',
            '    checks, reads = _check_rows(data)\n'
            '    differences = {}\n'
            '    for key, row in sorted(checks.items()):\n'
            '        bad = {key: value for key, value in row["fields"].items() if value["status"] == "不一致"}\n'
            '        if bad:\n'
            '            differences[row["issue_no"]] = bad\n',
        ),
        (
            '        "500网差异": differences,\n',
            '        "500网差异": differences,\n'
            '        "500网重读次数": {k: n - 1 for k, n in sorted(reads.items()) if n > 1},\n',
        ),
    ],
)

# C55：到点的信号不能被写日志吞掉
patch(
    "src/zucai/web_research_provider.py",
    [("class _RequestDeadline(Exception):", "class _RequestDeadline(BaseException):")],
)

# C63：当天的成绩单在存档里就写那一行
patch(
    "src/zucai/scoreboard/weekly.py",
    [
        (
            'def _load(archive, day, revision, previous):\n',
            'def current_card(archive, today):\n'
            '    """Path of the verified Friday edition already in the archive, if any."""\n'
            '    if today.weekday() != 4:\n'
            '        return None\n'
            '    try:\n'
            '        sequence, _ = _known_cards(_path(Path(archive), DIRECTORY), today)\n'
            '    except (ValueError, OSError):\n'
            '        LOG.warning("每周成绩单待核对，日报略过其链接")\n'
            '        return None\n'
            '    if not sequence:\n'
            '        return None\n'
            '    return f"{DIRECTORY}/{today}-{sequence}.md" if sequence > 1 else f"{DIRECTORY}/{today}.md"\n'
            '\n'
            '\n'
            'def _load(archive, day, revision, previous):\n',
        )
    ],
)
patch(
    "src/zucai/daily_digest.py",
    [
        (
            '    if weekly_scorecard:\n'
            '        from zucai.scoreboard.weekly import digest_card\n'
            '\n'
            '        if digest_card(archive, weekly_scorecard, today):\n',
            '    if weekly_scorecard or today.weekday() == 4:\n'
            '        from zucai.scoreboard.weekly import current_card, digest_card\n'
            '\n'
            '        weekly_scorecard = weekly_scorecard or current_card(archive, today)\n'
            '        if digest_card(archive, weekly_scorecard, today):\n',
        )
    ],
)

# C48：前一个销售日的场次，本班算的过程中开了球、以前发布过正式预测的，不算缺口
patch(
    "src/zucai/forecast_coverage.py",
    [
        (
            '        if day == yesterday:\n'
            '            kickoff = _time(row.get("kickoff_utc"))\n'
            '            if kickoff is None or kickoff <= as_of or row.get("kickoff_basis") == "placeholder":\n'
            '                continue\n',
            '        pool = candidates\n'
            '        if day == yesterday:\n'
            '            kickoff = _time(row.get("kickoff_utc"))\n'
            '            if kickoff is None or kickoff <= as_of or row.get("kickoff_basis") == "placeholder":\n'
            '                continue\n'
            '            # T190: a carry-over still open when this run ends needs this run\'s forecast.\n'
            '            # One that kicked off while this run computed keeps its earlier publication.\n'
            '            if kickoff > generated:\n'
            '                pool = current\n',
        ),
        ('            current if day == yesterday else candidates,\n', '            pool,\n'),
    ],
)
