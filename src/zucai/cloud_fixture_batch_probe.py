"""One manual, bounded comparison of the candidate APIF fixtures?ids response."""

import csv
import html
import json
import os
import re
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlencode

from zucai.cloud_apis import failure_reason
from zucai.cloud_probe import require_probe_actions
from zucai.fixture_batch import FINISHED, MAX_FIXTURES, batch_parameters, split_block, unpack_batch
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import fixture_identity, instant, parse_endpoint
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.fd_audit import append_unique
from zucai.stats_audit import iter_audit
from zucai.stats_direct import technical_competitions
from zucai.stats_schedule import fixture_season_region, match_units, plan
from zucai.stats_scope import DETAILS, catalogue_supports, read_directory, use_directory

AUDIT = "state/audit/apif_fixture_batch_probes.csv"
QUOTA = "state/api_football_quota.json"
MAX_REQUESTS = 11
SAMPLE_LIMIT = 50_000
BIG_FIVE = frozenset({39, 140, 135, 78, 61})
LEGACY_DOMESTIC = BIG_FIVE | {88, 94, 98, 292, 188, 113, 103, 244, 119, 253, 169}
GROUPS = ("current_complete", "current_missing", "historical_missing")
LABELS = dict(
    zip(GROUPS, ("本赛季五大已补齐", "本赛季其他联赛未补", "历史联赛和杯赛控制组"), strict=True)
)
FIELDS = (
    "run_id",
    "sequence",
    "group",
    "endpoint",
    "parameters",
    "observed_utc",
    "http",
    "results",
    "errors",
    "paging",
    "remaining_before",
    "remaining_after",
    "charged",
    "requests",
    "raw_sha256",
    "raw_path",
    "status",
    "reason",
    "fixtures",
    "comparisons",
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _individual_coverage(database, cutoff):
    """Require successful, nonempty, post-kickoff single-endpoint receipts."""
    path = Path(database).parent / "state/audit/stats_ingest_audit.csv"
    observations = defaultdict(dict)
    for row in iter_audit(path):
        endpoint = row["endpoint"]
        if endpoint not in DETAILS or row["outcome"] != "ingested":
            continue
        detail = json.loads(row["detail"])
        if not detail.get("valid_keys") or detail.get("rejected"):
            continue
        value = row["provider_fixture_id"]
        if not re.fullmatch(r"[1-9][0-9]*", value):
            continue
        raw_name = row["raw_location"].rsplit("/", 1)[-1]
        if not raw_name.startswith(f"stats-{endpoint}_"):
            continue
        at = instant(row["captured_utc"])
        if at > cutoff:
            continue
        previous = observations[value].get(endpoint)
        observations[value][endpoint] = at if previous is None else max(previous, at)
    return observations


def sample_batch_groups(database, now):
    """Use archived finished fixture identities and individual collection evidence only."""
    groups = {group: [] for group in GROUPS}
    controls = []
    leagues = technical_competitions()
    selection = plan(None, None, "statistics", now)
    coverage = _individual_coverage(database, now)
    for item, context in match_units(database, selection, now, daily=True):
        if context is None:
            continue
        try:
            identity = fixture_identity(context)
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
        key, code, season = (item[k] for k in ("fixture_id", "league_id", "season"))
        if (
            (key, code, season)
            != tuple(identity[k] for k in ("provider_fixture_id", "provider_league_id", "season"))
            or identity["status"] not in FINISHED | {"UNKNOWN"}
            or identity["kickoff_utc"] >= now
        ):
            continue
        kickoff = instant(item["kickoff_utc"])
        received = {endpoint for endpoint, at in coverage[key].items() if kickoff <= at <= now}
        current = fixture_season_region(kickoff, now, code, season) == "current"
        api_type = leagues[code].get("api_type")
        domestic = api_type == "League" or code in LEGACY_DOMESTIC
        sample = {**item, "identity": identity}
        if current and code in BIG_FIVE and received == set(DETAILS):
            destination, limit = groups[GROUPS[0]], MAX_FIXTURES
        elif current and domestic and code not in BIG_FIVE and not received:
            destination, limit = groups[GROUPS[1]], MAX_FIXTURES
        elif not current and season in (2023, 2024) and not received:
            if api_type == "Cup" and catalogue_supports(code, season, "statistics") is False:
                destination, limit = controls, 2
            elif domestic:
                destination, limit = groups[GROUPS[2]], MAX_FIXTURES - 2
            else:
                continue
        else:
            continue
        if len(destination) < limit:
            destination.append(sample)
    groups[GROUPS[2]].extend(controls)
    return groups


def _quota_clock(meta):
    headers = meta.get("quota_headers", {})
    limit = headers.get("x-ratelimit-requests-limit")
    remaining = headers.get("x-ratelimit-requests-remaining")
    if not meta.get("quota_headers_valid") or not all(
        isinstance(value, str) and value.isascii() and value.isdecimal()
        for value in (limit, remaining)
    ):
        return None
    if int(remaining) > int(limit):
        return None
    return instant(meta["fetched_at_utc"]).date(), int(limit), int(remaining)


def quota_charge(before, after):
    if before and after and before[:2] == after[:2] and before[2] >= after[2]:
        return before[2] - after[2]
    return None


def _compare_identity(expected, member):
    current = fixture_identity(member)
    fields = set(expected)
    if expected["status"] == "UNKNOWN":
        fields.remove("status")
    return sorted(key for key in fields if expected[key] != current[key])


def _inspect_batch(document, samples):
    ids = [item["fixture_id"] for item in samples]
    members, rejected, unexpected = unpack_batch(document, ids)
    observations, accepted = [], {}
    for item in samples:
        key = item["fixture_id"]
        observation = {k: item[k] for k in ("fixture_id", "league", "season", "match_id")}
        observation.update(expected_status=item["identity"]["status"], status="mismatch")
        member = members.get(key)
        if member is None:
            observation["reason"] = rejected[key]
        else:
            observation["returned_status"] = member["fixture"]["status"]["short"]
            try:
                differences = _compare_identity(item["identity"], member)
            except (KeyError, AttributeError, TypeError, ValueError):
                differences = ["identity"]
            if differences:
                observation["reason"] = "比赛身份对不上"
                observation["different_fields"] = differences
            else:
                observation["status"] = "ok"
                observation["blocks"] = {}
                accepted[key] = member
                for endpoint in DETAILS:
                    state, _payload, count = split_block(member, key, endpoint)
                    observation["blocks"][endpoint] = dict(status=state, rows=count)
        observations.append(observation)
    return dict(observations=observations, unexpected=unexpected), accepted


def _compare_rows(member, fixture_id, endpoint, single, observed):
    state, payload, _ = split_block(member, fixture_id, endpoint)
    if payload is None:
        return dict(fixture_id=fixture_id, endpoint=endpoint, status=state, fields=[])
    try:
        left = parse_endpoint(payload, endpoint=endpoint, fixture=member, captured_utc=observed)
        right = parse_endpoint(single, endpoint=endpoint, fixture=member, captured_utc=observed)
    except (KeyError, AttributeError, TypeError, ValueError):
        return dict(fixture_id=fixture_id, endpoint=endpoint, status="invalid", fields=[])
    fields = set()
    if len(left) != len(right):
        fields.add("row_count")
    for a, b in zip_longest(left, right, fillvalue={}):
        fields.update(
            field
            for field in a.keys() | b.keys()
            if field not in a or field not in b or a[field] != b[field]
        )
    return dict(
        fixture_id=fixture_id,
        endpoint=endpoint,
        status="different" if fields else "equal",
        batch_rows=len(left),
        single_rows=len(right),
        fields=sorted(fields),
    )


class _Probe:
    def __init__(self, client, run_id):
        self.client = client
        self.run_id = run_id
        self.requests = []
        self.previous = None
        self.stopped = False

    def request(self, group, endpoint, parameters):
        if (
            self.stopped
            or len(self.requests) >= MAX_REQUESTS
            or self.client.request_count >= MAX_REQUESTS
        ):
            raise ValueError("fixture-batch 探测已停止或到达请求上限")
        row = dict(
            run_id=self.run_id,
            sequence=len(self.requests) + 1,
            group=group,
            endpoint=endpoint,
            parameters=parameters,
            observed_utc=datetime.now(UTC).isoformat(),
            status="ok",
            remaining_before=self.previous[2] if self.previous else None,
        )
        self.requests.append(row)
        before = self.client.request_count
        self.client.pages = []
        try:
            self.client._request(
                API + "/" + endpoint + "?" + urlencode(parameters),
                name="probe-fixture-batch-" + endpoint.replace("/", "-"),
            )
        except (OSError, ValueError) as exc:
            row.update(status="error", reason=failure_reason(exc))
            self.stopped = isinstance(exc, QuotaExceeded)
        self.previous, document = None, None
        row["requests"] = self.client.request_count - before
        if self.client.pages:
            path = self.client.pages[-1]
            meta = self.client.store.load_metadata(path)
            raw = self.client.store.load(path)
            if sha256(raw).hexdigest() != meta["sha256"]:
                raise ValueError("探测原件哈希与回执不符")
            parsed = json.loads(raw)
            document = parsed if isinstance(parsed, dict) else {}
            self.previous = _quota_clock(meta)
            row.update(
                http=meta["status_code"],
                observed_utc=meta["fetched_at_utc"],
                raw_sha256=meta["sha256"],
                raw_path=path.relative_to(self.client.store.root).as_posix(),
                **{field: document.get(field) for field in ("results", "errors", "paging")},
            )
        row["remaining_after"] = self.previous[2] if self.previous else None
        return row, document

    def batch(self, group, samples):
        previous = self.previous
        row, document = self.request(
            group, "fixtures", batch_parameters(item["fixture_id"] for item in samples)
        )
        batch = {}
        try:
            inspection, batch = _inspect_batch(document, samples)
        except (KeyError, TypeError, ValueError):
            inspection = dict(
                observations=[
                    dict(
                        fixture_id=item["fixture_id"],
                        status="mismatch",
                        reason="批量响应外壳未核实",
                    )
                    for item in samples
                ],
                unexpected=[],
            )
            if row["status"] == "ok":
                row.update(status="error", reason="批量响应外壳未核实")
        row["fixtures"] = inspection
        row["charged"] = quota_charge(previous, self.previous) if row["requests"] == 1 else None
        return row, document, batch

    def single(self, fixture_id, endpoint):
        previous = self.previous
        row, document = self.request(GROUPS[0], f"fixtures/{endpoint}", {"fixture": fixture_id})
        row["charged"] = quota_charge(previous, self.previous) if row["requests"] == 1 else None
        return row, document


def _crop_detail(rows, endpoint):
    sample = []
    for row in rows[:2]:
        cropped = dict(row)
        for field in {
            "statistics": ("statistics",),
            "players": ("players",),
            "lineups": ("startXI", "substitutes"),
        }.get(endpoint, ()):
            if isinstance(cropped.get(field), list):
                cropped[field] = cropped[field][:1]
        sample.append(cropped)
    return sample


def _write_sample(root, run_id, batch, controls, singles):
    if not batch:
        return
    request, document, members = batch
    selected = [key for key in controls if key in members]
    if not selected:
        return
    retained = []
    for key in selected:
        row = members[key]
        member = {field: row[field] for field in ("fixture", "league", "teams")}
        for endpoint in DETAILS:
            block = row.get(endpoint)
            if isinstance(block, list) and all(isinstance(item, dict) for item in block):
                member[endpoint] = _crop_detail(block, endpoint)
        retained.append(member)
    comparisons = []
    for row, raw in singles:
        fixture_id = row["parameters"]["fixture"]
        if fixture_id not in selected or not isinstance((raw or {}).get("response"), list):
            continue
        rows = raw["response"]
        if any(not isinstance(item, dict) for item in rows):
            continue
        response = _crop_detail(rows, row["endpoint"].split("/")[-1])
        comparisons.append(
            dict(
                source_sha256=row["raw_sha256"],
                source_path=row["raw_path"],
                response={**raw, "response": response, "results": len(response)},
            )
        )
    sample = dict(
        run_id=run_id,
        cropped=True,
        source_sha256=request["raw_sha256"],
        source_path=request["raw_path"],
        requested_ids=request["parameters"]["ids"],
        batch={
            **document,
            "response": retained,
            "results": len(retained),
            "parameters": batch_parameters(selected),
        },
        singles=comparisons,
    )
    content = (_json(sample) + "\n").encode()
    if len(content) > SAMPLE_LIMIT:
        return
    dest = root / "raw/fixture-batch-evidence" / f"{run_id}.sample.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(dest, content)
    return dest.relative_to(root).as_posix()


def _save_audit(path, rows):
    append_unique(
        path,
        FIELDS,
        [
            {
                field: _json(value) if isinstance(value, (dict, list)) else value
                for field, value in row.items()
            }
            for row in rows
        ],
        lambda row: (row["run_id"], row["sequence"]),
    )


def collect_fixture_batch_probe(database, run_id, *, now=None):
    require_probe_actions()
    with use_directory(read_directory(Path(database).parent)):
        return _collect(database, run_id, now=now)


def _collect(database, run_id, *, now):
    if not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", run_id):
        raise ValueError("fixture-batch 探测运行编号无效")
    root = Path(database).parent
    audit = root / AUDIT
    if audit.exists():
        with audit.open(encoding="utf-8", newline="") as file:
            if any(row["run_id"] == run_id for row in csv.DictReader(file, strict=True)):
                raise ValueError("fixture-batch 探测运行编号已有记录")
    groups = sample_batch_groups(database, now or datetime.now(UTC))
    plan_sizes = {group: len(rows) for group, rows in groups.items()}
    report = dict(requests=0, status="partial", groups=plan_sizes, probes=[], sample=None)
    if set(plan_sizes.values()) != {MAX_FIXTURES}:
        report["reason"] = "三组必须各有 20 场合格的已完赛比赛，未发请求"
        _save_audit(
            audit,
            [
                dict(
                    run_id=run_id,
                    sequence="0",
                    status="skipped",
                    requests=0,
                    reason=report["reason"],
                    fixtures=plan_sizes,
                )
            ],
        )
        return report
    client = ApiFootball(store=RawStore(root / "raw"), quota_path=root / QUOTA)
    probe = _Probe(client, run_id)
    first_group = groups[GROUPS[0]]
    controls = [item["fixture_id"] for item in first_group[:2]]
    tasks = [(key, endpoint) for key in controls for endpoint in DETAILS]
    singles = []
    batches = {}
    sample = None
    try:
        # Start with one of the eight single requests to measure the first batch's
        # charge from an adjacent real server header without paying for /status.
        singles.append(probe.single(*tasks[0]))
        for group, fixtures in groups.items():
            if probe.stopped:
                break
            batches[group] = probe.batch(group, fixtures)
        for task in tasks[1:]:
            if probe.stopped:
                break
            singles.append(probe.single(*task))
        first = batches.get(GROUPS[0])
        if first:
            for row, doc in singles:
                fixture_id = row["parameters"]["fixture"]
                endpoint = row["endpoint"].split("/")[-1]
                member = first[2].get(fixture_id)
                if member is not None and row["status"] == "ok":
                    row["comparisons"] = _compare_rows(
                        member, fixture_id, endpoint, doc, row["observed_utc"]
                    )
                else:
                    row["comparisons"] = dict(
                        fixture_id=fixture_id, endpoint=endpoint, status="unavailable", fields=[]
                    )
            sample = _write_sample(root, run_id, first, controls, singles)
    finally:
        client.session.close()
        _save_audit(audit, probe.requests)
    report.update(requests=client.request_count, probes=probe.requests, sample=sample)
    if (
        len(probe.requests) == MAX_REQUESTS
        and sample
        and all(row["status"] == "ok" for row in probe.requests)
        and all(
            row.get("comparisons", {}).get("status") not in {"invalid", "unavailable"}
            for row in probe.requests
        )
    ):
        report["status"] = "complete"
    return report


def _cell(value):
    if value is None:
        return "无法推算"
    text = _json(value) if isinstance(value, (dict, list)) else str(value)
    return html.escape(text).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")[:300]


def write_summary(report):
    if not os.environ.get("GITHUB_STEP_SUMMARY"):
        return
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as file:
        file.write(f"### API-Football fixtures?ids 探测（{report['status']}）\n\n")
        file.write(f"实际 HTTP 请求 {report['requests']} 次，预算 {MAX_REQUESTS} 次。\n\n")
        file.write(
            "；".join(f"{LABELS[key]} {value}/20 场" for key, value in report["groups"].items())
            + "。\n\n"
        )
        if report.get("reason"):
            file.write(_cell(report["reason"]) + "。\n\n")
        file.write(
            "| 请求 | 组 | 端点 | HTTP | results | errors | paging |"
            " 请求前 | 请求后 | 推算扣次 | 备注 |\n"
        )
        file.write("|---|---|---|---|---|---|---|---|---|---|---|\n")
        for row in report["probes"]:
            fields = (
                "sequence",
                "group",
                "endpoint",
                "http",
                "results",
                "errors",
                "paging",
                "remaining_before",
                "remaining_after",
                "charged",
                "reason",
            )
            file.write("| " + " | ".join(_cell(row.get(k, "—")) for k in fields) + " |\n")
        file.write("\n额度仅用相邻同日、同日限额的服务端余量头推算。缺头或余量回升时无法推算。\n\n")
        file.write(
            "| 组 | 比赛 ID | 赛事 | 赛季 | 预期 / 实际状态 | 身份 | 统计 | 事件 | 首发 | 球员 |\n"
        )
        file.write("|---|---|---|---|---|---|---|---|---|---|\n")
        labels = dict(missing="缺", empty="空", invalid="结构不符", mismatch="对不上")
        for row in report["probes"]:
            inspection = row.get("fixtures", {})
            if inspection.get("unexpected"):
                file.write(
                    f"| {_cell(row['group'])} | 返回非请求编号 | — | — | — |"
                    f" {_cell(inspection['unexpected'])} | — | — | — | — |\n"
                )
            for item in inspection.get("observations", ()):
                blocks = item.get("blocks", {})
                counts = [
                    f"{value['rows']} 行" if value["status"] == "ok" else labels[value["status"]]
                    for endpoint in DETAILS
                    if (value := blocks.get(endpoint))
                ]
                values = [
                    row["group"],
                    item["fixture_id"],
                    item.get("league", "—"),
                    item.get("season", "—"),
                    f"{item.get('expected_status', '—')} / {item.get('returned_status', '—')}",
                    item.get("reason", "一致"),
                    *(counts or ["—"] * 4),
                ]
                file.write("| " + " | ".join(map(_cell, values)) + " |\n")
        file.write("\n| 对照比赛 | 端点 | 批量解析行 | 单问解析行 | 结论 | 差异字段 |\n")
        file.write("|---|---|---|---|---|---|\n")
        for row in report["probes"]:
            comparison = row.get("comparisons")
            if comparison:
                fields = ("fixture_id", "endpoint", "batch_rows", "single_rows", "status", "fields")
                file.write(
                    "| " + " | ".join(_cell(comparison.get(k, "—")) for k in fields) + " |\n"
                )
        file.write(f"\n审计 `{AUDIT}`。原件见本次 `apis-source-*` 附件。\n")
        file.write(f"裁剪样本 `{report['sample'] or '未取得'}`。\n\n")


def archive_fixture_batch_probe(archive, target, run_id, *, now=None):
    """Publish the audit and quota state without exporting an altered match snapshot."""
    from zucai.cloud_feeds import MANIFEST, restore_feeds

    require_probe_actions()
    before = (archive / MANIFEST).read_bytes()
    meta = restore_feeds(archive, target)
    updates = (AUDIT, QUOTA)
    previous = {}
    for key in updates:
        path = archive / key
        if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
            raise ValueError("fixture-batch 探测归档路径不安全")
        if path.exists() and key not in meta["files"]:
            raise ValueError("fixture-batch 遇到未登记的归档文件")
        previous[key] = path.read_bytes() if path.exists() else None
    report = collect_fixture_batch_probe(target, run_id, now=now)
    if (archive / MANIFEST).read_bytes() != before:
        raise ValueError("探测期间 feed 清单已更新")
    changed = []
    try:
        for key in updates:
            local = target.parent / key
            if not local.exists():
                continue
            raw = local.read_bytes()
            if raw == previous[key]:
                continue
            if key == AUDIT and previous[key] is not None and not raw.startswith(previous[key]):
                raise ValueError("fixture-batch 不能覆盖旧审计")
            path = archive / key
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, raw)
            changed.append(key)
            meta["files"][key] = sha256(raw).hexdigest()
        if changed:
            meta["files"] = dict(sorted(meta["files"].items()))
            _atomic_write(
                archive / MANIFEST, (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode()
            )
    except (OSError, ValueError):
        for key in changed:
            if previous[key] is None:
                (archive / key).unlink()
            else:
                _atomic_write(archive / key, previous[key])
        raise
    write_summary(report)
    return report
