"""Enable finished-fixture batches only after the reviewed provider probe."""

import json
import re

from zucai.sources.football_data import CONFIG_ROOT

POLICY = CONFIG_ROOT / "api_football/fixture_batch_backfill.json"


def confirmed_fixture_charge(path=None):
    document = json.loads((path or POLICY).read_bytes())
    if document == {"status": "unverified"}:
        return None
    if (
        not isinstance(document, dict)
        or set(document) != {"status", "run_id", "sample_sha256", "charge"}
        or document["status"] != "verified"
        or not re.fullmatch(r"[1-9][0-9]*", str(document["run_id"]))
        or not re.fullmatch(r"[0-9a-f]{64}", str(document["sample_sha256"]))
        or type(document["charge"]) is not int
        or not 1 <= document["charge"] < 20
    ):
        raise ValueError("批量技术数据缺少已核对的探测出处、样本哈希或有效扣费")
    return document["charge"]
