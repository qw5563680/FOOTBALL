"""Keep the owner's monthly review Issue equal to the archived pages.

One Issue holds everything: its body is the directory and every month is one comment below it.
This runs after the daily report is delivered and is never part of that delivery: every
failure is only logged.
"""

import logging
import re

from zucai.forecast_archive import _path
from zucai.scoreboard.monthly_review_render import TITLE, github_text, marker

LOG = logging.getLogger(__name__)
OWNER_TITLE = "足球项目：给所有者看的一页"
PAGE = re.compile(r"index|\d{4}-\d{2}")


def _only(found, name):
    if len(found) > 1:
        raise ValueError(f"有 {len(found)} 个都是「{name}」，分不清改哪一个")
    return found[0] if found else None


def _find(issues, wanted):
    return _only([i for i in issues if i["title"] == wanted and "pull_request" not in i], wanted)


def links(issues, repository):
    """Two lines for a new month's daily report Issue; empty when a page is missing."""
    try:
        pages = (
            ("项目进度", "给所有者看的一页", _find(issues, OWNER_TITLE)),
            ("命中率、爆冷、每个联赛", "每月复盘", _find(issues, TITLE)),
        )
    except ValueError:
        return ""
    lines = [
        f"- {what}：[{name}](https://github.com/{repository}/issues/{page['number']})"
        for what, name, page in pages
        if page
    ]
    return "\n\n" + "\n".join(lines) if lines else ""


def _text(item):
    return item.get("body") or ""


def _same(wanted, item):
    # Compare like the web editor, but copy the original line endings inside the note.
    return (
        wanted is not None
        and wanted.replace("\r\n", "\n").rstrip() == _text(item).replace("\r\n", "\n").rstrip()
    )


def _comments(api, path, months):
    """That month's comment, written by the program or by the repository owner."""
    ours = [c for c in api.pages(path) if c["user"]["login"] in {"github-actions[bot]", api.owner}]
    return {
        month: _only([c for c in ours if _text(c).startswith(marker(month))], month)
        for month in months
    }


def _publish(api, issues, archive, repository):
    folder = _path(archive, "scoreboard/monthly_review")
    pages = {
        path.stem: _path(folder, path.name).read_text(encoding="utf-8")
        for path in sorted(folder.glob("*.md"))
        if PAGE.fullmatch(path.stem)
    }
    if "index" not in pages:
        return
    issue = _find(issues, TITLE)
    if issue is None:
        LOG.warning("没有「%s」那一页，每月复盘没放上去", TITLE)
        return
    here, path = f"issues/{issue['number']}", f"{api.root}/issues/{issue['number']}/comments"
    months = [name for name in pages if name != "index"]
    for month in months:
        if pages[month].partition("\n")[0] != marker(month):
            raise ValueError(f"每月复盘 {month} 的存档和月份记号不符")
    targets = _comments(api, path, months)
    for month, comment in targets.items():
        if comment is None:
            # The markers are in the archived text, so a run that stops here is repaired later.
            targets[month] = api.request("POST", path, json={"body": pages[month]})
    site = f"https://github.com/{repository}"
    urls = {m: f"{site}/{here}#issuecomment-{c['id']}" for m, c in targets.items()}
    urls["index"] = f"{site}/{here}#issue-{issue['id']}"
    paths = {m: f"{api.root}/issues/comments/{c['id']}" for m, c in targets.items()}
    targets["index"], paths["index"] = issue, f"{api.root}/{here}"
    files = f"{site}/blob/data/football-feeds/scoreboard"
    for name, item in targets.items():
        wanted = github_text(pages[name], _text(item), urls, files)
        if _same(wanted, item):
            continue
        # Read again right before writing: a note typed since the listing must survive.
        fresh = api.request("GET", paths[name])
        if name != "index" and not _text(fresh).startswith(marker(name)):
            LOG.warning("每月复盘 %s 的月份记号已变，这一块不改", name)
            continue
        wanted = github_text(pages[name], _text(fresh), urls, files)
        if _same(wanted, fresh):
            continue
        if wanted is None:
            LOG.warning("每月复盘 %s 里手写那一段的记号不对，这一块不改", name)
            continue
        api.request("PATCH", paths[name], json={"body": wanted})
        LOG.info("每月复盘 %s 更新了", name)
    for page in (issue, _find(issues, OWNER_TITLE)):
        if page:
            api.pin_current(page, None)


def update(api, issues, archive, repository):
    try:
        _publish(api, issues, archive, repository)
    except Exception:
        LOG.exception("每月复盘没放上去，日报不受影响")
