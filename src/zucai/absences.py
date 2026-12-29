"""Versioned absence documents for a single frozen forecast or web observation."""

import hashlib
import html
import json
import logging
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from zucai.formal_model import frozen_formal_model, matches_formal_prediction, model_uses_absences

LOG = logging.getLogger(__name__)
_BEIJING = timezone(timedelta(hours=8))
WEB_FACTS_CONFIG = Path(__file__).resolve().parents[2] / "data" / "web_facts.json"
SIDES = "home", "away"
LISTED = "已列出"
OTHER_SIDE_LISTED = "页内有本场但未列出该队"
MATCH_NOT_LISTED = "页内没有本场"
UNAVAILABLE = "未取得"
NOT_MENTIONED = "来源未提及"
PLAYER_STATUSES = {"确定缺阵", "存疑", "复出可用"}
APIF_STATUS = {"Missing Fixture": "确定缺阵", "Questionable": "存疑"}
IDENTITY_PATHS = {"index", "index+read_time", "read_time", "direct", None}
APIF_SIDE_STATUSES = {LISTED, OTHER_SIDE_LISTED, MATCH_NOT_LISTED, UNAVAILABLE}
SIDE_FIELDS = {"status", "reason_code", "missing_n", "questionable_n", "records"}
PAGE_FIELDS = {"collected_utc", "raw_sha256", "raw_location"}
APIF_EVIDENCE = PAGE_FIELDS - {"collected_utc"}
PERSON_FIELDS = {
    "match_id",
    "side",
    "player_name",
    "player_id",
    "status",
    "reason",
    "source",
    "evidence",
    "source_date",
    "collected_utc",
    "run_id",
}
WEB_ONLY = {"quote", "provenance", "freshness"}
WEB_FIELDS = {
    "schema_version",
    "match_id",
    "run_id",
    "kickoff_utc",
    "collected_utc",
    "status",
    "home",
    "away",
    "lineups",
    "truncated",
    "prompt_version",
    "prompt_sha256",
    "raw_sha256",
}
LINEUP_FIELDS = {"side", "status", "evidence", "source_date"} | WEB_ONLY
APIF_FIELDS = {"schema_version", "batch_id", "run_id", "as_of_utc", "generated_utc", "matches"}
APIF_MATCH = {"match_id", "status", "home", "away", "identity_path", "model_used", "page"}
_WEB_ATTACHMENT_FIELDS = APIF_FIELDS | {"enabled_at_utc"}
_WEB_POINTER_FIELDS = {"path", "sha256", "run_id", "collected_utc", "status"}
_WEB_DISABLED = "每日开关没开"
_WEB_MISSING = "这场没有任何联网记录"
_WEB_UNUSABLE = "有联网记录但截点前无可用版本"
_JC_ID = re.compile(r"jc:[0-9]+")
_WEB_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_MARKET_TERMS = re.compile(
    r"赔率|賠率|盘口|盤口|水位|胜率|勝率|概率|機率|几率|賠付|赔付|投注|下注|串关|串關"
    r"|让球|讓球|大小球|欧赔|歐賠|亚盘|亞盤|足彩推荐|竞彩推荐|競彩推薦|\d\s*[%٪]"
    r"|(?:主[胜勝]|客[胜勝]|平局)\s*[:=]?\s*\(?\s*\d+\.\d+"
    r"|\b(?:home|away)\s+(?:team\s+)?(?:to\s+)?(?:win|victory)\s*"
    r"(?:(?:at\b|[:=])\s*)?\(?\s*\d+\.\d+"
    r"|\b(?:odds|bookmakers?|sportsbooks?|money\s?lines?|handicaps?|wager(?:s|ing)?|"
    r"bets?|betting|parlays?|probabilit(?:y|ies)|likelihood|win\s+rate|percent(?:age)?|"
    r"point\s+spread|over\s*/\s*under)\b",
    re.IGNORECASE | re.ASCII,
)
_OUTCOME_TERMS = re.compile(
    r"(?:预测|預測|预计|預計|预估|預估|看好|倾向|傾向|有望|将|將)[^。.!?！？,，;；]{0,32}"
    r"(?:比分|赛果|賽果|结果|結果|主胜|主勝|客胜|客勝|获胜|獲勝|取胜|取勝|"
    r"赢球|贏球|打平|平局|战平|戰平|拿下|全取三分|战胜|戰勝|击败|擊敗)"
    r"|胜负判断|勝負判斷|比分预测|比分預測|赛果预测|賽果預測"
    r"|\b(?:score\s+(?:prediction|forecast|pick)|match\s+(?:prediction|forecast|pick)|"
    r"predictions?|predicts?(?:\s+(?:a|the))?\s+(?:win|draw|score|result|victory)|"
    r"(?:will|should|to)\s+(?:win|beat|draw|prevail)|"
    r"(?:expected|favou?red|likely|tipped)\s+to\s+(?:win|beat|draw|prevail))\b"
    r"|\b(?:final|correct)\s+score\s*[:：]",
    re.IGNORECASE | re.ASCII,
)
_LINEUP_PROJECTION = re.compile(
    r"\b(?:predicted\s+(?:starting\s+)?line[- ]?ups?|(?:starting\s+)?line[- ]?up\s+predictions?)\b",
    re.IGNORECASE,
)
_WEB_STATUS = re.compile(
    r"(?:ok|no_info|unparsed:(?:no_valid_lines|truncated)|identity_not_confirmed|"
    r"provider_failed:[a-zA-Z0-9_:-]+|budget_exhausted)"
)


def _instant(value):
    instant = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("缺阵证据时间缺少时区")
    return instant.astimezone(UTC)


def _record_keys(value, fields):
    return isinstance(value, dict) and value.keys() == fields


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _label(value):
    return isinstance(value, str) and bool(value.strip())


def _safe_text(value, *, lineup=False):
    if not _label(value):
        return False
    norm = unicodedata.normalize("NFKC", html.unescape(value))
    if lineup:
        norm = _LINEUP_PROJECTION.sub("", norm)
    return not bool(_MARKET_TERMS.search(norm) or _OUTCOME_TERMS.search(norm))


def _safe_url(value):
    if not _label(value) or any(c.isspace() or c in '<>"\\' for c in value):
        return False
    parsed = urlsplit(value)
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
    )


def trusted(record):
    return record["provenance"] != "none" and record["freshness"] == "ok"


def _cited(row, document, *, lineup=False):
    urls, source_date = row["evidence"], row["source_date"]
    age_allowed = _instant(document["kickoff_utc"]).astimezone(_BEIJING).date() - timedelta(days=7)
    latest_date = _instant(document["collected_utc"]).astimezone(_BEIJING).date()
    published = date.fromisoformat(source_date) if source_date is not None else None
    return (
        row["provenance"] in {"annotation", "snippet_name", "none"}
        and row["freshness"] in {"ok", "unverified"}
        and _safe_text(row["quote"], lineup=lineup)
        and isinstance(urls, list)
        and all(_safe_url(url) for url in urls)
        and (bool(urls) == (row["provenance"] != "none"))
        and (published is None or published.isoformat() == source_date)
        and (
            not trusted(row) or (published is not None and age_allowed <= published <= latest_date)
        )
    )


def _web_side(value, document, side):
    if not _record_keys(value, SIDE_FIELDS) or not isinstance(value["records"], list):
        return False
    status = value["status"]
    if status not in {LISTED, NOT_MENTIONED, UNAVAILABLE, f"未取得：{document['status']}"}:
        return False
    counted = set()
    for row in value["records"]:
        if (
            not _record_keys(row, PERSON_FIELDS | WEB_ONLY)
            or row["match_id"] != document["match_id"]
            or row["side"] != side
            or row["status"] not in PLAYER_STATUSES
            or row["source"] != "web"
            or not _safe_text(row["player_name"])
            or not _safe_text(row["reason"])
            or row["player_id"] is not None
            and not _label(row["player_id"])
            or _instant(row["collected_utc"]) != _instant(document["collected_utc"])
            or row["run_id"] != document["run_id"]
            or not _cited(row, document)
        ):
            return False
        if trusted(row):
            counted.add((row["player_name"], row["status"]))
    if status == LISTED:
        return (
            document["status"] == "ok"
            and bool(counted)
            and value["reason_code"] is None
            and type(value["missing_n"]) is int
            and type(value["questionable_n"]) is int
            and value["missing_n"] == sum(status == "确定缺阵" for _, status in counted)
            and value["questionable_n"] == sum(status == "存疑" for _, status in counted)
        )
    return (
        not counted
        and (value["reason_code"] is None or value["reason_code"] == document["status"])
        and value["missing_n"] is None
        and value["questionable_n"] is None
    )


def validate_web_document(document):
    """Reject an entire file containing unofficial fields or unverifiable counts."""
    try:
        if not isinstance(document, dict):
            return None
        fields = WEB_FIELDS
        if document.get("status") == "budget_exhausted" and "budget_reason" in document:
            fields = WEB_FIELDS | {"budget_reason"}
            if document["budget_reason"] not in {"time", "cost"}:
                return None
        if (
            document.keys() != fields
            or type(document["schema_version"]) is not int
            or document["schema_version"] != 1
            or not _label(document["match_id"])
            or not _label(document["run_id"])
            or not _label(document["prompt_version"])
            or not _sha(document["prompt_sha256"])
            or document["raw_sha256"] is not None
            and not _sha(document["raw_sha256"])
            or type(document["truncated"]) is not bool
            or _WEB_STATUS.fullmatch(document["status"]) is None
            or _instant(document["collected_utc"]) >= _instant(document["kickoff_utc"])
            or not all(_web_side(document[side], document, side) for side in SIDES)
            or not isinstance(document["lineups"], list)
            or any(
                not _record_keys(row, LINEUP_FIELDS)
                or row["side"] not in SIDES
                or row["status"] not in {"OFFICIAL", "PREDICTED"}
                or not _cited(row, document, lineup=True)
                for row in document["lineups"]
            )
        ):
            return None
        return document
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None


def web_enable_time():
    """Read the daily display switch and its recorded UTC start together."""
    try:
        config = json.loads(WEB_FACTS_CONFIG.read_bytes())
        if config["enabled"] is True:
            return _instant(config["enabled_at_utc"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return None


def _web_directory(match_id, day):
    return f"web_research/facts/{day}/{match_id.replace(':', '-', 1)}"


def select_web_document(
    archive, match_id, kickoff_utc, as_of_utc, enabled_at, *, fallback_day=None
):
    """Return the latest validated record with its source hash, or the reason it is absent."""
    from zucai.forecast_archive import _path

    if enabled_at is None:
        return None, _WEB_DISABLED
    if not _JC_ID.fullmatch(match_id):
        return None, _WEB_MISSING
    kickoff = _instant(kickoff_utc) if kickoff_utc is not None else None
    day = kickoff.astimezone(_BEIJING).date() if kickoff is not None else fallback_day
    if day is None:
        return None, _WEB_MISSING
    directory = _web_directory(match_id, day)
    enabled_at, cutoff = _instant(enabled_at), _instant(as_of_utc)
    try:
        paths = sorted(_path(archive, directory).iterdir())
    except FileNotFoundError:
        return None, _WEB_MISSING
    records = [p for p in paths if p.suffix == ".json" and not p.name.endswith(".raw.json")]
    choices = []
    for path in records:
        try:
            relative = f"{directory}/{path.name}"
            content = _path(archive, relative).read_bytes()
            document = validate_web_document(json.loads(content))
            if document is None or document["match_id"] != match_id:
                continue
            stamp = _instant(document["collected_utc"])
            run_id = document["run_id"]
            if (
                not enabled_at < stamp < cutoff
                or _instant(document["kickoff_utc"]) != kickoff
                or path.stem != run_id
            ):
                continue
            choices.append((stamp, run_id, document, relative, hashlib.sha256(content).hexdigest()))
        except (OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError):
            LOG.warning("联网缺阵冻结件无法读取")
    if choices:
        return max(choices, key=lambda item: item[:2])[2:], None
    return None, _WEB_UNUSABLE if records else _WEB_MISSING


def _web_matches(batch):
    return {
        row["match_id"]: row.get("kickoff_utc")
        for row in batch.get("predictions", ())
        if not row.get("sfc_only") and _JC_ID.fullmatch(row["match_id"])
    }


def make_web_facts_attachment(archive, batch, run_id, *, generated_utc, enabled_at):
    output = {}
    for match_id, kickoff in sorted(_web_matches(batch).items()):
        selected, reason = select_web_document(
            archive,
            match_id,
            kickoff,
            batch["as_of_utc"],
            enabled_at,
            fallback_day=batch.get("input", {}).get("kickoff_date_beijing"),
        )
        if selected is None:
            output[match_id] = {"reason": reason}
            continue
        document, path, sha = selected
        output[match_id] = {
            "path": path,
            "sha256": sha,
            **{name: document[name] for name in ("run_id", "collected_utc", "status")},
        }
    return {
        "schema_version": 1,
        "batch_id": batch["batch_id"],
        "run_id": run_id,
        "as_of_utc": _instant(batch["as_of_utc"]).isoformat(),
        "generated_utc": _instant(generated_utc).isoformat(),
        "enabled_at_utc": _instant(enabled_at).isoformat() if enabled_at is not None else None,
        "matches": output,
    }


def _valid_web_pointer(match_id, kickoff_utc, pointer, enabled, cutoff):
    if _record_keys(pointer, {"reason"}):
        reasons = {_WEB_DISABLED} if enabled is None else {_WEB_MISSING, _WEB_UNUSABLE}
        return pointer["reason"] in reasons
    if not _record_keys(pointer, _WEB_POINTER_FIELDS) or enabled is None or kickoff_utc is None:
        return False
    kickoff = _instant(kickoff_utc)
    collected = _instant(pointer["collected_utc"])
    directory = _web_directory(match_id, kickoff.astimezone(_BEIJING).date())
    run_id = pointer["run_id"]
    return (
        enabled < collected < min(cutoff, kickoff)
        and _WEB_RUN_ID.fullmatch(run_id) is not None
        and not run_id.endswith(".raw")
        and pointer["path"] == f"{directory}/{run_id}.json"
        and _sha(pointer["sha256"])
        and _WEB_STATUS.fullmatch(pointer["status"]) is not None
    )


def validate_web_facts_attachment(document, batch, run_id):
    """Check the frozen pointers against the batch and its recorded enable time."""
    try:
        cutoff = _instant(batch["as_of_utc"])
        enabled_at = document["enabled_at_utc"]
        enabled = _instant(enabled_at) if enabled_at is not None else None
        matches = _web_matches(batch)
        valid = (
            _record_keys(document, _WEB_ATTACHMENT_FIELDS)
            and type(document["schema_version"]) is int
            and document["schema_version"] == 1
            and document["batch_id"] == batch["batch_id"]
            and document["run_id"] == run_id
            and _instant(document["as_of_utc"]) == cutoff
            and _instant(document["generated_utc"]) >= cutoff
            and isinstance(document["matches"], dict)
            and document["matches"].keys() == matches.keys()
            and all(
                _valid_web_pointer(
                    match_id, kickoff, document["matches"][match_id], enabled, cutoff
                )
                for match_id, kickoff in matches.items()
            )
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        valid = False
    if not valid:
        raise ValueError("联网记录清单格式或归属批次不符")
    return document


def _apif_side(match_id, side, features, page, run_id, default_reason):
    metrics = features.get(side, {})
    missing = metrics.get("missing_n", {})
    status = features.get("sides", {}).get(side, {}).get("status", UNAVAILABLE)
    if status != LISTED:
        return {
            "status": status,
            "reason_code": missing.get("missing_reason") or default_reason,
            "missing_n": None,
            "questionable_n": None,
            "records": [],
        }
    rows = features["sides"][side]["records"]
    records = [
        {
            "match_id": match_id,
            "side": side,
            "player_name": row["player_name"] if _label(row.get("player_name")) else None,
            "player_id": str(row["player_id"]),
            "status": APIF_STATUS[row["injury_type"]],
            "reason": row.get("reason"),
            "source": "apif",
            "evidence": {key: page[key] for key in sorted(APIF_EVIDENCE)},
            "source_date": None,
            "collected_utc": page["collected_utc"],
            "run_id": run_id,
        }
        for row in rows
    ]
    return {
        "status": status,
        "reason_code": None,
        "missing_n": missing["value"],
        "questionable_n": metrics["questionable_n"]["value"],
        "records": records,
    }


def batch_match_ids(batch):
    return {
        row["match_id"]
        for field in ("predictions", "exclusions")
        for row in batch.get(field, ())
        if row.get("match_id")
    }


def make_apif_document(
    batch,
    run_id,
    matches,
    *,
    generated_utc,
    default_reason="rows_restore_failed",
    allow_at_cutoff=None,
):
    """Freeze the API page. Only the formal worker can attest to using this input."""
    output = {}
    for match_id in sorted(batch_match_ids(batch)):
        features = (matches or {}).get(match_id, {})
        page = features.get("page")
        match = {
            side: _apif_side(match_id, side, features, page, run_id, default_reason)
            for side in SIDES
        }
        output[match_id] = {
            "match_id": match_id,
            "status": "ok"
            if any(match[side]["status"] != UNAVAILABLE for side in SIDES)
            else UNAVAILABLE,
            **match,
            "identity_path": features.get("identity_path"),
            "model_used": False,
            "page": page,
        }
    return validate_apif_document(
        {
            "schema_version": 1,
            "batch_id": batch["batch_id"],
            "run_id": run_id,
            "as_of_utc": _instant(batch["as_of_utc"]).isoformat(),
            "generated_utc": _instant(generated_utc).isoformat(),
            "matches": output,
        },
        batch,
        run_id,
        allow_at_cutoff=allow_at_cutoff,
    )


def formal_used_roster(formal, prediction, roster):
    """Match the selected T148 row's model inputs to both sides of this API page."""
    if (
        not model_uses_absences(formal)
        or not prediction
        or prediction.get("status") != "predicted"
        or prediction["match_id"] != roster["match_id"]
        or not matches_formal_prediction(prediction, formal.fields())
    ):
        return False
    impact = prediction.get("absences")
    if (
        not impact
        or impact["reason"] is not None
        or not any(roster[side]["status"] == LISTED for side in SIDES)
    ):
        return False
    return all(
        impact[side]["missing_n"] == roster[side]["missing_n"]
        and (
            roster[side]["status"] != LISTED
            or (
                impact[side]["source"] == "captured"
                and _instant(impact[side]["captured_utc"])
                == _instant(roster["page"]["collected_utc"])
            )
        )
        for side in SIDES
    )


def record_formal_usage(document, batch):
    """Finalize the exact roster supplied to the formal calculation, before publication."""
    formal = frozen_formal_model(batch)
    rows = {row["match_id"]: row for row in batch["predictions"]}
    return {
        **document,
        "matches": {
            key: dict(roster, model_used=formal_used_roster(formal, rows.get(key), roster))
            for key, roster in document["matches"].items()
        },
    }


def _valid_apif_match(match_id, match, document, *, allow_at_cutoff=False):
    if (
        not _record_keys(match, APIF_MATCH)
        or match["match_id"] != match_id
        or match["status"] not in {"ok", UNAVAILABLE}
        or match["identity_path"] not in IDENTITY_PATHS
        or type(match["model_used"]) is not bool
    ):
        return False
    page = match["page"]
    if page is not None and (
        not _record_keys(page, PAGE_FIELDS)
        or not _sha(page["raw_sha256"])
        or not _label(page["raw_location"])
    ):
        return False
    if page is not None:
        captured = _instant(page["collected_utc"])
        cutoff = _instant(document["as_of_utc"])
        if captured > cutoff or (captured == cutoff and not allow_at_cutoff):
            return False
    for side in SIDES:
        value = match[side]
        if (
            not _record_keys(value, SIDE_FIELDS)
            or value["status"] not in APIF_SIDE_STATUSES
            or not isinstance(value["records"], list)
        ):
            return False
        if value["status"] != LISTED:
            if (
                value["missing_n"] is not None
                or value["questionable_n"] is not None
                or value["records"]
                or not _label(value["reason_code"])
            ):
                return False
            continue
        records = value["records"]
        if (
            not page
            or not records
            or value["reason_code"] is not None
            or type(value["missing_n"]) is not int
            or type(value["questionable_n"]) is not int
            or any(
                not _record_keys(row, PERSON_FIELDS)
                or row["match_id"] != match_id
                or row["side"] != side
                or row["status"] not in APIF_STATUS.values()
                or row["source"] != "apif"
                or not _label(row["player_id"])
                or row["player_name"] is not None
                and not _label(row["player_name"])
                or row["reason"] is not None
                and not isinstance(row["reason"], str)
                or row["run_id"] != document["run_id"]
                or row["source_date"] is not None
                or not _record_keys(row["evidence"], APIF_EVIDENCE)
                or any(row["evidence"][key] != page[key] for key in APIF_EVIDENCE)
                or _instant(row["collected_utc"]) != _instant(page["collected_utc"])
                for row in records
            )
            or len({row["player_id"] for row in records}) != len(records)
            or value["missing_n"] != sum(row["status"] == "确定缺阵" for row in records)
            or value["questionable_n"] != sum(row["status"] == "存疑" for row in records)
        ):
            return False
    return (match["status"] == "ok") == any(
        match[side]["status"] != UNAVAILABLE for side in SIDES
    ) and (not match["model_used"] or any(match[side]["status"] == LISTED for side in SIDES))


def _valid_formal_usage(matches, batch):
    used = {key: roster for key, roster in matches.items() if roster["model_used"]}
    if not used:
        return True
    if (
        "formal_model" not in batch
        and "models" not in batch
        and all(row.keys() == {"match_id"} for row in batch.get("predictions", ()))
    ):
        # In CLI match-list mode there is no parent forecast to check. Only the counts are inputs.
        return True
    formal = frozen_formal_model(batch)
    if not model_uses_absences(formal):
        return False
    if "predictions" not in batch:
        # The digest validates the selected row separately after applying its display scope.
        return True
    rows = {row["match_id"]: row for row in batch["predictions"]}
    return all(formal_used_roster(formal, rows.get(key), roster) for key, roster in used.items())


def validate_apif_document(document, batch, run_id, *, allow_at_cutoff=None):
    try:
        if allow_at_cutoff is None and "metric_profile" in batch:
            from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE

            full_profile = batch["metric_profile"] == FULL_METRIC_PROFILE
            allow_at_cutoff = full_profile and model_uses_absences(frozen_formal_model(batch))
        valid = (
            _record_keys(document, APIF_FIELDS)
            and type(document["schema_version"]) is int
            and document["schema_version"] == 1
            and document["batch_id"] == batch["batch_id"]
            and document["run_id"] == run_id
            and _instant(document["as_of_utc"]) == _instant(batch["as_of_utc"])
            and _instant(document["generated_utc"]) >= _instant(document["as_of_utc"])
            and isinstance(document["matches"], dict)
            and ("predictions" not in batch or document["matches"].keys() == batch_match_ids(batch))
            and all(
                _valid_apif_match(k, v, document, allow_at_cutoff=allow_at_cutoff)
                for k, v in document["matches"].items()
            )
            and _valid_formal_usage(document["matches"], batch)
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        valid = False
    if not valid:
        raise ValueError("缺阵冻结文件格式或归属批次不符")
    return document
