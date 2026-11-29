"""Independently verify official and web evidence for one frozen trial or offline replay."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path

from zucai.prematch.schema import apif_attribution
from zucai.sources.apif_stats import instant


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


@contextmanager
def official_evidence(args, cutoff, deadline, needed):
    """Open only the supplied DB read-only; never create a provider or migrate it."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from zucai.prematch.history import History

    if (
        not needed
        or args.db is None
        or args.apif_raw_dir is None
        or not args.apif_raw_dir.is_dir()
        or args.apif_raw_dir.is_symlink()
    ):
        yield None
        return
    database = args.db.resolve()
    if not database.is_file():
        raise EvidenceError("官方证据需要已有只读数据库")
    engine = create_engine(
        "sqlite+pysqlite://",
        creator=lambda: sqlite3.connect(database.as_uri() + "?mode=ro", uri=True),
    )
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA query_only=ON")
            connection.exec_driver_sql("BEGIN")
            with Session(bind=connection, autoflush=False) as session:
                yield OfficialEvidence(History(session), args, cutoff, deadline)
    finally:
        engine.dispose()


class OfficialEvidence:
    """Reparse contained raw receipts against the read-only, authenticated fixture index."""

    def __init__(self, history, args, cutoff, deadline):
        self.history, self.destination = history, args.evidence_dir
        self.cutoff, self.deadline = cutoff, deadline
        self.paths = {}
        root = args.apif_raw_dir
        if not root.is_dir() or root.is_symlink():
            return
        base = root.resolve()
        for path in sorted(root.rglob("*.json")):
            metadata = path.with_suffix(path.suffix + ".meta.json")
            if path.name.endswith(".meta.json") or not metadata.is_file():
                continue
            if any(
                file.is_symlink() or not file.resolve().is_relative_to(base)
                for file in (path, metadata)
            ):
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.paths.setdefault(digest, []).append(path)

    def verify(self, game, side, key, cell):
        from zucai.prematch.official import _FIELDS, _facts, _fixture
        from zucai.prematch.schema import SIDES, numeric

        if (
            side not in SIDES
            or key not in _FIELDS
            or cell.get("provider") != "apif"
            or cell.get("source_method") != "apif_api"
            or cell.get("period") != "90"
            or not numeric(key, cell.get("value"))
        ):
            return None
        fixture = _fixture(self.history, game, self.cutoff)
        if fixture is None:
            return None
        for path in self.paths.get(cell.get("source_sha256"), ()):
            parsed = _facts(path, fixture, {(key, side)}, self.cutoff, self.deadline, "archive")
            if parsed is None:
                continue
            try:
                matching = (
                    cell["provider_fixture_id"] == parsed["provider_fixture_id"]
                    and cell["url"] == parsed["url"]
                    and instant(cell["captured_utc"]) == instant(parsed["captured_utc"])
                    and instant(cell["source_fetched_utc"]) == instant(parsed["source_fetched_utc"])
                    and any(
                        fact["key"] == key and fact[side] == cell["value"]
                        for fact in parsed["facts"]
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
            if not matching:
                continue
            metadata = path.with_suffix(path.suffix + ".meta.json")
            meta_sha = hashlib.sha256(metadata.read_bytes()).hexdigest()
            name = parsed["source_sha256"] + "-" + meta_sha[:16] + ".json"
            target = self.destination / "official" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            shutil.copyfile(metadata, target.with_suffix(".json.meta.json"))
            return {
                "match_id": game["match_id"],
                "league": game["league"],
                "side": side,
                "field": key,
                "provider": "apif",
                "provider_fixture_id": parsed["provider_fixture_id"],
                "source_method": "apif_api",
                "archive_value": None,
                "value": cell["value"],
                "official_value": cell["value"],
                "url": parsed["url"],
                "raw_sha256": parsed["source_sha256"],
                "sidecar_sha256": meta_sha,
                "captured_utc": parsed["captured_utc"],
                "fetched_utc": parsed["source_fetched_utc"],
                "raw_file": "official/" + name,
                "sidecar_file": "official/" + name + ".meta.json",
            }
        return None


def verify_web(game, side, key, cell, receipts, cutoff, start, offline):
    if cell.get("source_method") != "deepseek_fetch":
        return None
    receipt = receipts.get((cell["url"], cell["source_sha256"], cell["source_fetched_utc"]))
    if not receipt:
        return None
    file, publications = receipt
    body = file.read_text(encoding="utf-8")
    quote = cell.get("quote")
    fetched = instant(cell["source_fetched_utc"])
    captured = instant(cell["captured_utc"])
    published = instant(cell["published_utc"])
    if not (
        cell["published_utc"] in publications
        and (offline or start <= fetched)
        and fetched <= captured <= cutoff
        and instant(game["kickoff_utc"]) <= published <= fetched
        and quote
        and quote in body
    ):
        return None
    if cell.get("provider") == "apif" and not apif_attribution(cell["url"], body):
        return None
    return {
        "match_id": game["match_id"],
        "league": game["league"],
        "side": side,
        "field": key,
        "source_method": "deepseek_fetch",
        "archive_value": None,
        "value": cell["value"],
        "web_value": cell["value"],
        "quote": quote,
        "url": cell["url"],
        "page_sha256": cell["source_sha256"],
        "published_utc": cell["published_utc"],
        "fetched_utc": cell["source_fetched_utc"],
    }


def feature_evidence(packet, row, contributions):
    from zucai.prematch.inputs import model_inputs

    evidence = dict(zip(("home", "away"), model_inputs(packet, with_evidence=True), strict=True))
    for side, fields in contributions.items():
        for name, claimed in fields.items():
            actual = evidence.get(side, {}).get(name)
            if (
                actual is None
                or type(claimed.get("value")) not in (int, float)
                or claimed["value"] != actual["value"]
            ):
                raise EvidenceError("报告的特征值与冻结输入重算不符")
    for field, source in (("apif_input_features", "apif_n"), ("web_input_features", "web_n")):
        expected = {
            name
            for side, fields in contributions.items()
            for name in fields
            if evidence[side][name].get(source, 0)
        }
        if set(row.get(field, ())) != expected:
            raise EvidenceError("报告的特征来源与冻结输入重算不符")
    return evidence


def verify_forecast(args, receipts, summary):
    batch = json.loads((args.prediction_dir / "forecast.json").read_bytes())
    web_requests = batch["provider_requests"]
    api_requests = batch.get("api_football_requests", 0)
    if any(type(value) is not int or value < 0 for value in (web_requests, api_requests)):
        raise EvidenceError("来源请求计数无效")
    summary.update(
        prediction_file_present=True,
        requests=web_requests,
        web_requests=web_requests,
        provider_requests=web_requests,
        official_requests=api_requests,
        api_football_requests=api_requests,
        estimated_usd=batch["estimated_usd"],
        billed_usd=None,
        generated_utc=batch["generated_utc"],
    )
    counts = summary["source_counts"]
    counts["official"]["requests"], counts["web"]["requests"] = api_requests, web_requests
    rows = batch["predictions"]
    expected_mode = "historical_replay" if args.offline else "prematch"
    if batch["mode"] != expected_mode or len(rows) != 1 or rows[0]["match_id"] != args.match_id:
        raise EvidenceError("运行模式或目标比赛不符")
    row = rows[0]
    predicted = row["status"] == "predicted"
    if not predicted:
        summary["reason"] = row.get("reason") or "prediction_not_generated"
        if not row.get("input_file"):
            return
    target = row["target"]
    cutoff = instant(row["cutoff_utc"])
    start = instant(batch["started_utc"])
    generated = instant(batch["generated_utc"])
    kickoff = instant(target["kickoff_utc"])
    name = Path(row["input_file"])
    if name.name != str(name):
        raise EvidenceError("冻结输入文件名无效")
    raw = (args.prediction_dir / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["input_sha256"]:
        raise EvidenceError("冻结输入哈希不符")
    packet = json.loads(raw)
    if packet["target"] != target or packet["cutoff_utc"] != row["cutoff_utc"]:
        raise EvidenceError("冻结输入与预测不对应")
    contributions = row.get("feature_contributions", {}) if predicted else {}
    measurements = list(added_measurements(packet, contributions))
    for _, _, _, cell, uses in measurements:
        if cell.get("url"):
            source = "official" if cell.get("source_method") == "apif_api" else "web"
            counts[source]["added"] += 1
            counts[source]["used"] += bool(uses)
    recomputed = {
        name: {key: counts[source][key] for key in ("added", "used")}
        for name, source in (("apif", "official"), ("web", "web"))
    }
    reported = row.get("historical_supplements")
    summary.update(
        recomputed_historical_supplements=recomputed, reported_historical_supplements=reported
    )
    if reported != recomputed or any(
        type(reported[source][key]) is not int
        for source in ("apif", "web")
        for key in ("added", "used")
    ):
        raise EvidenceError("报告的新增/入模计数与冻结输入逐格重算不符")
    if args.offline:
        if (
            web_requests
            or api_requests
            or not (cutoff < kickoff and cutoff <= generated and start <= generated)
        ):
            raise EvidenceError("离线归档核对须零两类请求并使用赛前截点")
    elif not start <= cutoff <= generated < kickoff or web_requests + api_requests < 1:
        raise EvidenceError("未核实赛前真实调用")
    evidence = feature_evidence(packet, row, contributions) if predicted else {}
    needed = any(cell.get("source_method") == "apif_api" for _, _, _, cell, _ in measurements)
    needed = needed or any(game.get("statistics_apif") for game in packet["games"].values())
    with official_evidence(args, cutoff, kickoff, needed) as official:
        for game, side, key, cell, uses in measurements:
            if not cell.get("url"):
                continue
            source = "official" if cell.get("source_method") == "apif_api" else "web"
            names = row.get(
                "apif_input_features" if source == "official" else "web_input_features", []
            )
            features = [
                {"prediction_side": pred_side, "name": feature, "value": value}
                for (pred_side, feature), value in sorted(uses.items())
                if feature in names
                and evidence[pred_side][feature].get(
                    "apif_n" if source == "official" else "web_n", 0
                )
            ]
            proof = (
                (official.verify(game, side, key, cell) if official else None)
                if source == "official"
                else verify_web(game, side, key, cell, receipts, cutoff, start, args.offline)
            )
            if proof is not None and source == "official" and not args.offline:
                if api_requests < 1 or not start <= instant(proof["fetched_utc"]) <= instant(
                    proof["captured_utc"]
                ):
                    proof = None
            if proof is not None:
                counts[source]["verified_added"] += 1
                proof.update(
                    features=features,
                    used=bool(uses),
                    receipt_timing="preexisting_archive"
                    if instant(proof["fetched_utc"]) < start
                    else "captured_during_trial",
                )
                summary["source_evidence"][source].append(proof)
            if uses and (proof is None or not features):
                summary["unverified_provider_fields"].append(
                    {
                        "match_id": game["match_id"],
                        "side": side,
                        "field": key,
                        "source_method": cell.get("source_method"),
                        "provider": cell.get("provider"),
                        "reason": "model_used_field_without_verified_source_or_feature",
                    }
                )
            elif uses:
                counts[source]["verified_used"] += 1
                summary["verified_" + source + "_historical_fields"].append(proof)
                summary["verified_historical_fields"].append(proof)
        # A conflict must retain both source receipts without crediting an unused value.
        if official:
            for game in packet["games"].values():
                for side, values in game.get("statistics_apif", {}).items():
                    for key, candidates in values.items():
                        for cell in candidates:
                            proof = official.verify(game, side, key, cell)
                            if proof is not None:
                                proof.update(selected=game["statistics"][side].get(key) == cell)
                                summary["official_candidate_evidence"].append(proof)
    verified = summary["verified_historical_fields"]
    summary.update(
        input_sha256=row["input_sha256"],
        verified=predicted and bool(verified),
    )
    if predicted:
        summary.update(
            probabilities=row["probabilities"],
            score=row["score"],
            reason=None if verified else "no_new_historical_field_verified",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--match-id", required=True)
    for name in ("fact-store", "prediction-dir", "evidence-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--apif-raw-dir", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "match_id": args.match_id,
        "verified": False,
        "verified_historical_fields": [],
        "verified_official_historical_fields": [],
        "verified_web_historical_fields": [],
        "official_candidate_evidence": [],
        "source_evidence": {"official": [], "web": []},
        "source_counts": {
            source: dict(requests=0, added=0, used=0, verified_added=0, verified_used=0)
            for source in ("official", "web")
        },
        "verification_mode": "offline_archive_replay" if args.offline else "live_prematch",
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
            mode = "离线归档回放核对" if args.offline else "赛前真实运行核对"
            print(f"### 同联赛新增资料实际进入球队模型 · {mode} · {verdict}", file=out)
            for source, label in (("official", "官方接口"), ("web", "网页")):
                counts = summary["source_counts"][source]
                print(
                    f"\n{label}请求 {counts['requests']} 次，新增 {counts['added']} 项，"
                    f"实际入模 {counts['used']} 项，独立核实入模 {counts['verified_used']} 项。",
                    file=out,
                )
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
