"""Real frozen SFC rows and conservative refusals through the offline proposal command."""

import json
import shutil
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from zucai.identity_sfc_notice import MATCH_FILE, TEAM_FILE, main, propose
from zucai.sfc_notice_approvals import evidence_digest

ROOT = Path(__file__).resolve().parents[1] / "data/fixtures/t175"
# Frozen with the archive: the checked-in table changes each time the owner approves a name.
ALIASES = ROOT / "api_football_aliases.json"
TARGET, WITNESS = "state/sfc/26181.json", "state/sfc/26171.json"
PROVENANCE = json.loads((ROOT / "provenance.json").read_bytes())
DATA_COMMIT = PROVENANCE["data_commit"]
NOTICE_SHA = "51d292815bf70ce8861fd3440249a6c61e8a6f1c419661eb896a95e9e8f08f28"


def _run(archive, aliases=None):
    return propose(
        archive,
        data_commit=DATA_COMMIT,
        aliases=json.loads(ALIASES.read_bytes()) if aliases is None else aliases,
    )


def _replace(archive, key, change):
    path = archive / key
    if path.suffix == ".jsonl":
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        change(rows)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    else:
        body = json.loads(path.read_bytes())
        change(body)
        path.write_text(json.dumps(body, ensure_ascii=False) + "\n")
    _pin(archive, key)


def _pin(archive, key):
    manifest = archive / "feed_manifest.json"
    body = json.loads(manifest.read_bytes())
    body["files"][key] = sha256((archive / key).read_bytes()).hexdigest()
    manifest.write_text(json.dumps(body, ensure_ascii=False) + "\n")


@pytest.fixture
def archive(tmp_path):
    dest = tmp_path / "feeds"
    shutil.copytree(ROOT, dest)
    return dest


def test_t175_real_26181_archive_to_cli(tmp_path):
    out = tmp_path / "proposal"
    main(
        [
            "--archive",
            str(ROOT),
            "--data-commit",
            DATA_COMMIT,
            "--aliases",
            str(ALIASES),
            "--out",
            str(out),
        ]
    )
    result = json.loads((out / "proposals.json").read_bytes())
    proposals = result["proposals"]
    assert [row["canonical"] for row in proposals] == ["亚拉腊", "索菲亚列夫斯基"]
    assert [row["provider_team_id"] for row in proposals] == ["3683", "646"]
    assert {row["league"] for row in proposals} == {"欧罗巴"}
    expected = [
        (2, "apif:1636216", "奈梅亨", "413", "87469", "亚拉腊", "17:45"),
        (10, "apif:1636284", "利勒斯特", "321", "1207", "索斯基", "20:00"),
    ]
    for row, item in zip(proposals, expected, strict=True):
        evidence = row["evidence"]
        keys = (
            "seq",
            "match_id",
            "opponent",
            "opponent_provider_team_id",
            "provider_listed_team_id",
            "listed_name",
        )
        assert tuple(evidence[key] for key in keys) == item[:-1]
        assert evidence["kickoff_utc"] == f"2026-12-10T{item[-1]}:00+00:00"
        assert evidence["side"] == "home" and evidence["data_commit"] == DATA_COMMIT
        assert evidence["notice_sha256"] == NOTICE_SHA
        assert evidence["notice_url"] == "https://www.sporttery.cn/ctzc/zcgg/20261201/10057069.html"
        assert all(
            sha256((ROOT / key).read_bytes()).hexdigest() == digest
            for key, digest in evidence["files"].items()
        )
        assert row["evidence_sha256"] == evidence_digest(evidence)
    assert proposals[0]["evidence"]["opponent_notice_witness"] is None
    bridge = proposals[1]["evidence"]["opponent_notice_witness"]
    assert bridge == {
        "issue_no": "26171",
        "seq": 10,
        "side": "away",
        "official_name": "利勒斯特罗姆",
        "match_id": "apif:1636294",
        "sfc_state": WITNESS,
    }
    assert WITNESS in proposals[1]["evidence"]["files"]
    assert not result["refusals"]
    report = (out / "README.md").read_text()
    assert "2026-12-11 01:45" in report and "2026-12-11 04:00" in report
    assert "体彩名「亚拉腊」" in report and "体彩名「索菲亚列夫斯基」" in report


def _target(rows):
    return next(row for row in rows if row[0] == "apif:1636216")


def _opponent(rows):
    return next(row for row in rows if row[1] == "奈梅亨")


def _name_exists(rows):
    row = _opponent(rows)
    row[2] = json.dumps([*json.loads(row[2]), " 亚拉腊队 "])


def _different_clock(rows):
    _target(rows)[5] = "2026-12-10T17:50:00.000000Z"


def _unbound(rows):
    row = _opponent(rows)
    row[2] = json.dumps(
        [alias for alias in json.loads(row[2]) if not alias.startswith("apif:欧罗巴:")]
    )


def _second_match(rows):
    rows.append(["apif:9999991", *_target(rows)[1:]])


def _already_bound(rows):
    row = _opponent(rows)
    row[2] = json.dumps([*json.loads(row[2]), "apif:别的赛事:team:3683"])


def _missing_notice_slot(body):
    notice = body["issue"]["official_verification"]["official"]
    notice["fixtures"] = [item for item in notice["fixtures"] if item["seq"] != 2]


@pytest.mark.parametrize(
    ("key", "change", "refusal"),
    [
        (TEAM_FILE, _name_exists, "name_exists"),
        (MATCH_FILE, _different_clock, "kickoff_mismatch"),
        (TEAM_FILE, _unbound, "opponent_unbound"),
        (MATCH_FILE, _second_match, "multiple_fixtures"),
        (TEAM_FILE, _already_bound, "provider_id_bound"),
        (TARGET, _missing_notice_slot, "notice_fixture_missing"),
    ],
)
def test_t175_refuses_each_specific_missing_requirement(archive, key, change, refusal):
    _replace(archive, key, change)
    result = _run(archive)
    assert [row["provider_team_id"] for row in result["proposals"]] == ["646"]
    [record] = result["refusals"]
    assert record["reason_code"] == refusal and record["reason"]
    assert (record["issue_no"], record["seq"], record["side"]) == ("26181", 2, "home")
    if refusal == "multiple_fixtures":
        assert record["candidate_ids"] == ["apif:1636216", "apif:9999991"]


def test_t175_refuses_conflicting_official_names_and_lists_both(archive):
    body = json.loads((archive / TARGET).read_bytes())
    issue = deepcopy(body["issue"])
    check = issue["official_verification"]
    new_number, changed_name = "26182", "另外的官方队名"
    issue["issue_no"] = check["issue_no"] = check["official"]["issue_no"] = new_number
    check["official"]["fixtures"][1]["home"] = changed_name
    for row in issue["snapshot"]:
        if row["seq"] != 2:
            row["mapping_evidence"].pop("pending_short_names", None)
    key = f"state/sfc/{new_number}.json"
    (archive / key).write_text(json.dumps(dict(body, issue=issue), ensure_ascii=False) + "\n")
    _pin(archive, key)
    result = _run(archive)
    assert [row["provider_team_id"] for row in result["proposals"]] == ["646"]
    conflicts = result["refusals"]
    assert [r["reason_code"] for r in conflicts] == ["conflicting_notice_names"] * 2
    assert [(c["issue_no"], c["notice_name"]) for c in conflicts[0]["notice_names"]] == [
        ("26181", "亚拉腊"),
        ("26182", changed_name),
    ]


def test_t175_does_not_infer_the_known_opponent_from_a_similar_name(archive):
    def change(body):
        prior = body["issue"]["official_verification"]["last_known_official"]
        prior["fixtures"][9]["away"] = "利勒斯特罗姆青年队"

    _replace(archive, WITNESS, change)
    result = _run(archive)
    assert [row["provider_team_id"] for row in result["proposals"]] == ["3683"]
    [record] = result["refusals"]
    assert record["reason_code"] == "opponent_unverified"


def test_t175_refuses_a_stored_opponent_binding_that_is_no_longer_approved(archive):
    aliases = json.loads(ALIASES.read_bytes())
    aliases["欧罗巴"]["413"] = {
        "status": "proposed",
        "canonical": "奈梅亨",
        "binding_scope": {"leagues": ["欧协联"], "category": "club/men/senior/first"},
    }
    result = _run(archive, aliases)
    assert [proposal["provider_team_id"] for proposal in result["proposals"]] == ["646"]
    [refusal] = result["refusals"]
    assert refusal["reason_code"] == "opponent_unbound"


def test_t175_refuses_unchecked_archive_byte_change(archive):
    path = archive / TARGET
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="归档 SHA256 不一致：state/sfc/26181.json"):
        _run(archive)
