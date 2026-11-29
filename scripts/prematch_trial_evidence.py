"""Export one live trial's source receipts and verify historical data actually used."""

import argparse
import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from zucai.prematch.schema import apif_attribution


class EvidenceError(ValueError):
    """An error whose message is safe to include in the artifact."""


def export_cache(cache, destination):
    """Export public page bodies, allowed status fields and hashes, never the cache itself."""
    pages = destination / "pages"
    pages.mkdir()
    receipts = {}
    with (
        closing(sqlite3.connect(cache.resolve().as_uri() + "?mode=ro", uri=True)) as db,
        (destination / "requests.jsonl").open("w", encoding="utf-8") as log,
    ):
        for started, captured, payload in db.execute(
            "SELECT started, captured, payload FROM searches ORDER BY started, query"
        ):
            row = json.loads(payload) if payload else {}
            query = row.get("query", {})
            error = row.get("error") or {}
            usage = row.get("usage") or {}
            record = {
                "started": started,
                "captured": captured,
                "status": row.get("status", "incomplete"),
                "kind": query.get("kind"),
                "identity": query.get("identity"),
                "missing_fields": query.get("missing_fields", []),
                "reason": row.get("reason"),
                "error_code": error.get("code"),
                "http_status": error.get("http_status"),
                "rejections": row.get("rejections", []),
                "accepted_count": len(row.get("facts", [])),
                "research_tokens": {
                    key: usage[key]
                    for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                    if isinstance(usage.get(key), int)
                },
                "pages": [],
            }
            for url, page in row.get("source_receipts", {}).items():
                item = {
                    "url": url,
                    "published_times": page.get("dates", []),
                    "printed_times": page.get("original_dates", []),
                    "fetched_utc": page.get("fetched_utc"),
                    "http_error": (page.get("fetch_error") or {}).get("http_status"),
                    "body_sha256": page.get("body_sha256"),
                }
                record["pages"].append(item)
                digest = item["body_sha256"]
                bodies = page.get("text") or []
                if not digest or len(bodies) != 1:
                    continue
                raw = bodies[0].encode("utf-8")
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise EvidenceError("原页哈希与缓存声明不符")
                file = pages / (digest + ".txt")
                if not file.exists():
                    file.write_bytes(raw)
                receipts[url, digest, item["fetched_utc"]] = (file, item["published_times"])
                item["file"] = "pages/" + file.name
            print(json.dumps(record, ensure_ascii=False), file=log)
    return receipts


def added_measurements(packet, contributions):
    # Use the same field-to-feature mapping as the audited, pinned prediction version.
    from zucai.prematch.audit import _historical_uses, _match_cell, _stat_features
    from zucai.prematch.schema import METRICS, SIDES

    for game in packet["games"].values():
        if game["league"] != packet["target"]["league"]:
            raise EvidenceError("冻结输入混入跨联赛比赛")
        archived = game.get("archived") or {}
        for key, name in (("goals", "goals"), ("half", "half_goals")):
            current = _match_cell(game, key)
            if not current or archived.get(key) is not None:
                continue
            used = {}
            for side in SIDES:
                used.update(_historical_uses(packet, game, side, [name], contributions))
            yield game, "match", key, current, used
        for side in SIDES:
            stats = game["statistics"][side]
            for key in METRICS:
                current = stats.get(key)
                if not current or game["statistics_archived"][side].get(key) is not None:
                    continue
                names = _stat_features(stats, key, current)
                used = _historical_uses(packet, game, side, names, contributions)
                yield game, side, key, current, used


def verify_forecast(args, receipts, summary):
    batch = json.loads((args.prediction_dir / "forecast.json").read_bytes())
    summary.update(
        prediction_file_present=True,
        requests=batch["provider_requests"],
        estimated_usd=batch["estimated_usd"],
        billed_usd=None,
        generated_utc=batch["generated_utc"],
    )
    rows = batch["predictions"]
    if batch["mode"] != "prematch" or len(rows) != 1 or rows[0]["match_id"] != args.match_id:
        raise EvidenceError("运行模式或目标比赛不符")
    row = rows[0]
    if row["status"] != "predicted":
        summary["reason"] = row.get("reason") or "prediction_not_generated"
        return
    target = row["target"]
    cutoff = datetime.fromisoformat(row["cutoff_utc"])
    start = datetime.fromisoformat(batch["started_utc"])
    generated = datetime.fromisoformat(batch["generated_utc"])
    kickoff = datetime.fromisoformat(target["kickoff_utc"])
    if not start <= cutoff <= generated < kickoff or batch["provider_requests"] < 1:
        raise EvidenceError("未核实赛前真实调用")
    name = Path(row["input_file"])
    if name.name != str(name):
        raise EvidenceError("冻结输入文件名无效")
    raw = (args.prediction_dir / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["input_sha256"]:
        raise EvidenceError("冻结输入哈希不符")
    packet = json.loads(raw)
    if packet["target"] != target or packet["cutoff_utc"] != row["cutoff_utc"]:
        raise EvidenceError("冻结输入与预测不对应")
    verified = summary["verified_historical_fields"]
    for game, side, key, cell, uses in added_measurements(packet, row["feature_contributions"]):
        if not uses or cell.get("source_method") != "deepseek_fetch":
            continue
        receipt = receipts.get((cell["url"], cell["source_sha256"], cell["source_fetched_utc"]))
        if not receipt:
            continue
        file, publications = receipt
        body = file.read_text(encoding="utf-8")
        quote = cell.get("quote")
        fetched = datetime.fromisoformat(cell["source_fetched_utc"])
        captured = datetime.fromisoformat(cell["captured_utc"])
        published = datetime.fromisoformat(cell["published_utc"])
        if not (
            cell["published_utc"] in publications
            and start <= fetched <= captured <= cutoff
            and datetime.fromisoformat(game["kickoff_utc"]) <= published <= fetched
            and quote
            and quote in body
        ):
            continue
        features = [
            {"prediction_side": pred_side, "name": feature, "value": value}
            for (pred_side, feature), value in sorted(uses.items())
            if feature in row["web_input_features"]
        ]
        if not features:
            continue
        if cell.get("provider") == "apif" and not apif_attribution(cell["url"], body):
            summary["unverified_provider_fields"].append(
                {"match_id": game["match_id"], "field": key, "url": cell["url"], "provider": "apif"}
            )
            continue
        verified.append(
            {
                "match_id": game["match_id"],
                "league": game["league"],
                "side": side,
                "field": key,
                "archive_value": None,
                "web_value": cell["value"],
                "quote": quote,
                "url": cell["url"],
                "page_sha256": cell["source_sha256"],
                "published_utc": cell["published_utc"],
                "fetched_utc": cell["source_fetched_utc"],
                "features": features,
            }
        )
    summary.update(
        input_sha256=row["input_sha256"],
        probabilities=row["probabilities"],
        score=row["score"],
        verified=bool(verified),
        reason=None if verified else "no_new_historical_field_verified",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--match-id", required=True)
    for name in ("fact-store", "prediction-dir", "evidence-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "match_id": args.match_id,
        "verified": False,
        "verified_historical_fields": [],
        "unverified_provider_fields": [],
        "estimated_usd": None,
        "billed_usd": None,
        "errors": [],
    }
    receipts = {}
    try:
        receipts = export_cache(args.fact_store, args.evidence_dir)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
        summary["errors"].append(
            "source_cache: " + (str(exc) if isinstance(exc, EvidenceError) else type(exc).__name__)
        )
    try:
        verify_forecast(args, receipts, summary)
    except (OSError, ImportError, KeyError, TypeError, ValueError) as exc:
        summary["errors"].append(
            "forecast: " + (str(exc) if isinstance(exc, EvidenceError) else type(exc).__name__)
        )
    summary["fetched_receipts"] = len(receipts)
    request_log = args.evidence_dir / "requests.jsonl"
    stops = Counter()
    if request_log.exists():
        for line in request_log.read_text(encoding="utf-8").splitlines():
            request = json.loads(line)
            stops.update(request["rejections"])
            if not request["accepted_count"] and not request["rejections"]:
                stops[request["reason"] or request["error_code"] or request["status"]] += 1
    summary["rejection_counts"] = dict(stops)
    if summary["unverified_provider_fields"]:
        summary["reason"] = "model_used_field_with_unverified_provider"
    summary["verified"] = bool(
        summary["verified"] and not summary["errors"] and not summary["unverified_provider_fields"]
    )
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        verdict = "已核实" if summary["verified"] else "未核实"
        charge = summary["estimated_usd"] if summary["estimated_usd"] is not None else "未知"
        with Path(step_summary).open("a", encoding="utf-8") as out:
            print(f"### 同联赛网页资料实际进入球队模型 · {verdict}", file=out)
            print(
                f"\n核实原页 {len(receipts)} 份，新增并实际入模的历史字段 "
                f"{len(summary['verified_historical_fields'])} 项。",
                file=out,
            )
            print(f"\n本地估算费用（美元） {charge}。实际扣款以平台账单为准。", file=out)
            if stops:
                print(
                    "\n未采纳原因及次数：" + "，".join(f"{k} × {n}" for k, n in stops.items()),
                    file=out,
                )
            if summary["verified"]:
                probs = summary["probabilities"]
                print(
                    f"\n90 分钟胜平负为主胜 {probs['h']:.2%}、平 {probs['d']:.2%}、"
                    f"客胜 {probs['a']:.2%}。",
                    file=out,
                )
            print(
                "\n运行附件内的 evidence/summary.json 列出新增值、来源、采集时间和入模指标。"
                "逐场对照在 prediction/audit-*.md。",
                file=out,
            )
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    (args.evidence_dir / "summary.json").write_text(text + "\n", encoding="utf-8")
    print("赛前同联赛新增数据入模", "已核实" if summary["verified"] else "未核实")
    return 0 if summary["verified"] and not summary["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
