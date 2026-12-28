"""T249（清单 C65）：拿存着的清单和日报重算，看换模型那一刻已经开球的比赛怎么写。

用哪棵树的程序，就把 PYTHONPATH 指到哪棵树的 src；主干和 PR 各跑一遍，再比输出。只读，不联网。

  python c65_recount.py lists   <数据分支目录>
  python c65_recount.py reports <数据分支目录> <输出目录>
  python c65_recount.py one     <数据分支目录> <存着的日报.md> <那份日报的 UTC 时间>

数据分支目录里要有：feed_manifest.json、forecast_manifest.json、
forecasts/ 下的 forecast.json 和 coverage.json、state/audit/（jc_catalog*、jc_skipped*）、
state/publication/、state/sfc/；reports、one 还要 state/matches.jsonl、teams.jsonl、results.jsonl。
第二版：日报那一段照 PR #586 的写法走（按发布时间取最后一份；开球没开球按覆盖清单写成的时刻算）。
"""

import inspect
import json
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

from zucai import digest_context, forecast_coverage
from zucai.daily_digest import audit_rows
from zucai.digest_context import (
    archived_matches,
    formal_report_context,
    frozen_exclusions,
    frozen_rows,
    jc_digest_batch,
    kickoff_day,
    latest_catalog_rows,
    prediction_window,
    scoped_catalog,
)
from zucai.digest_display import _day, _instant
from zucai.digest_views import jc_sales_day_section
from zucai.forecast_publication import publication_times
from zucai.formal_model import (
    GOAL_PRICING,
    formal_predictions,
    formal_row_context,
    frozen_formal_model,
)

EARLIER = getattr(forecast_coverage, "_earlier_model", None)  # 新函数；主干没有
FILL = getattr(digest_context, "earlier_model_rows", None)  # 新函数；主干没有
SENT = "published_jc" in inspect.signature(frozen_rows).parameters  # #586 多出来的参数


def read(path):
    return json.loads(Path(path).read_bytes())


def load(archive):
    manifest = read(archive / "forecast_manifest.json")
    published = publication_times(archive, manifest, require_legacy_history=False)
    runs = sorted(manifest["runs"].values(), key=lambda run: run["generated_utc"])
    batches = {}
    for run in runs:
        for day, entry in run["forecasts"].items():
            path = entry["path"] + "/forecast.json"
            batches[path] = (run, day, read(archive / path))
    return runs, batches, published


def lists(archive):
    """每一份存着的覆盖清单：每一行该不该算「正式预测」、是哪几个数，用现在这棵树的规矩重判一遍。"""
    runs, batches, published = load(archive)
    sent = defaultdict(list)
    for path, (run, _, batch) in batches.items():
        kept = {k: batch[k] for k in ("batch_id", "generated_utc", "as_of_utc", "mode")}
        receipt = {"published_utc": published.get(path, {}).get("published_utc")}
        for row in formal_predictions(batch):
            full = {**row, **formal_row_context(batch), **kept, **receipt, "forecast_path": path}
            sent[row["match_id"]].append((run["run_id"], full))
    count = Counter()
    for run in runs:
        if not run.get("coverage_path"):
            continue
        count["清单"] += 1
        document = read(archive / run["coverage_path"])
        as_of, generated = _instant(document["as_of_utc"]), _instant(document["generated_utc"])
        model = frozen_formal_model(run)
        for scope in ("jc", "jc_previous", "sfc"):
            for row in (r for rows in document.get(scope, {}).values() for r in rows):
                count["行"] += 1
                count["没有正式预测的行"] += not row["formal"]
                here, own, other = [], [], []
                for run_id, said in sent.get(row["match_id"], ()):
                    if run_id == run["run_id"]:
                        here.append(dict(said, published_utc=said["generated_utc"]))
                    elif _instant(said["generated_utc"]) <= as_of:
                        (own if frozen_formal_model(said) == model else other).append(said)
                rows = here if scope == "jc_previous" else here + own
                where = (row["identity"], forecast_coverage._time(row["kickoff_utc"]), generated)
                kind = "sfc" if scope == "sfc" else "jc"
                found = forecast_coverage._formal(rows, *where, kind)
                if found is None and EARLIER and kind == "jc":
                    found = EARLIER(rows, other, *where)
                numbers = found and found["model_probabilities"]
                if bool(found) == row["formal"] and numbers == row["formal_probabilities"]:
                    continue
                count["和存着的不一样的行"] += 1
                print(run["run_id"], run["generated_utc"][:16], scope, row["match_id"], end=" ")
                print(row["home"], "–", row["away"], "| 存着：", row["reason"], end=" ")
                print(
                    "| 重算：", numbers, found and (found.get("formal_by"), found["generated_utc"])
                )
    print(dict(count))


def frozen_clock(archive, runs, batch, published, at):
    """日报拿来判断「开球没开球」的那个时刻：同一班的覆盖清单写成的时刻；没有清单就用批次自己的。"""
    model, found = frozen_formal_model(batch), None
    for run in runs:
        path = run.get("coverage_path")
        stamp = published.get(path, {}).get("published_utc")
        if path and stamp and _instant(stamp) <= at and frozen_formal_model(run) == model:
            sheet = read(archive / path)
            key = (_instant(sheet["generated_utc"]), _instant(stamp), path)
            found = max(found or (key, sheet), (key, sheet), key=lambda item: item[0])
    return found[1] if found and found[1]["as_of_utc"] == batch.get("as_of_utc") else batch


def section(archive, feed, runs, batches, published, at, matches):
    """某一刻的日报里「竞彩销售日」那一段（照 daily_digest.generate 的先后）。"""
    formal, shown = [], []
    for path, (run, day, batch) in batches.items():
        if _instant(batch["generated_utc"]) <= at:
            batch = {**batch, "predictions": formal_predictions(batch)}
            formal.append((path, batch))
            batch = jc_digest_batch(batch, spillover=day in run.get("jc_extra_dates", []))
            if batch is not None:
                shown.append((day, path, batch))
    latest_batch, switch = formal_report_context(formal, published, at)
    selection = frozen_formal_model(latest_batch)
    catalog = audit_rows(archive, feed, "jc_catalog", at, all_shards=True)
    skipped = audit_rows(archive, feed, "jc_skipped", at, all_shards=True)
    kickoffs = {
        row["match_id"]: row["kickoff_utc"]
        for row in sorted(latest_catalog_rows(catalog), key=lambda r: _instant(r["captured_utc"]))
        if not row.get("jc_backup_gap") and kickoff_day(row) is not None
    }
    current = shown
    if switch or any(batch.get("formal_model") == GOAL_PRICING for _, batch in formal):
        current = [
            entry
            for entry in shown
            if frozen_formal_model(entry[2]) == selection
            and (stamp := published.get(entry[1], {}).get("published_utc"))
            and _instant(stamp) <= at
        ]
    exclusions = frozen_exclusions(current, at, kickoffs=kickoffs)
    view, sent = dict(publications=published, kickoffs=kickoffs), {}
    extra = {"published_jc": sent} if SENT and current is not shown else {}
    latest, _ = frozen_rows(shown, matches, at, **view, **extra)
    mine = latest if current is shown else frozen_rows(current, matches, at, **view)[0]
    if SENT:
        clock = frozen_clock(archive, runs, latest_batch, published, at) if latest_batch else None
        mine = mine | FILL(sent, mine, exclusions, clock)
    elif FILL:
        mine = mine | FILL(latest, mine, exclusions, latest_batch)
    window = prediction_window(current, at, scoped_catalog(catalog, at))
    return "\n".join(
        jc_sales_day_section(
            catalog,
            skipped,
            mine,
            exclusions,
            _day(at),
            window=window,
            goal_pricing=selection.name == GOAL_PRICING,
        )
    ).strip()


def jc_matches(archive, feed):
    rows = archived_matches(archive, feed)
    return {key: row for key, row in rows.items() if row["source"] == "jc"}


def reports(archive, out):
    """每一班发出去 10 分钟后的那一段，一班一个文件；两棵树各出一份再 diff -r。"""
    runs, batches, published = load(archive)
    feed = read(archive / "feed_manifest.json")
    matches = jc_matches(archive, feed)
    out.mkdir(parents=True)
    for run in runs:
        paths = [entry["path"] + "/forecast.json" for entry in run["forecasts"].values()]
        stamps = [published.get(p, {}).get("published_utc") or run["generated_utc"] for p in paths]
        at = _instant(max(stamps, default=run["generated_utc"])) + timedelta(minutes=10)
        text = section(archive, feed, runs, batches, published, at, matches)
        (out / f"{run['run_id']}.md").write_text(text + "\n", encoding="utf-8")
    print("班", len(runs))


def one(archive, stored, moment):
    """拿一份真发过的日报对：那一段是不是一字不差；不一样就把两边不一样的行印出来。"""
    text = Path(stored).read_text(encoding="utf-8")
    real = "## 竞彩销售日" + text.split("## 竞彩销售日", 1)[1].split("\n## ", 1)[0]
    runs, batches, published = load(archive)
    feed = read(archive / "feed_manifest.json")
    matches = jc_matches(archive, feed)
    mine = section(archive, feed, runs, batches, published, _instant(moment), matches)
    print("和当时发的一字不差：", mine == real.strip())
    old, new = real.strip().splitlines(), mine.splitlines()
    print(*["当时 " + line for line in old if line not in new], sep="\n")
    print(*["重算 " + line for line in new if line not in old], sep="\n")


if __name__ == "__main__":
    work, folder, *rest = sys.argv[1:]
    dict(lists=lists, reports=lambda a, o: reports(a, Path(o)), one=one)[work](Path(folder), *rest)
