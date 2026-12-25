# T223 试改第二步：同一份回答再读——有行被挡的老回执不算「读过」，重读的新回执记得下。只改试改树里的真副本。
import sys, pathlib
root = pathlib.Path(sys.argv[1])
def sub(path, old, new):
    p = root / path; s = p.read_text(encoding="utf-8"); assert s.count(old) == 1, (path, old[:40], s.count(old))
    p.write_text(s.replace(old, new), encoding="utf-8")
# R1（直接读审计的那条路）
sub("stats_storage.py",
    "            # Older roster receipts could accept the other side and reject this side's player ID.\n"
    "            and not (\n"
    "                endpoint in {\"lineups\", \"players\"} and json.loads(row[\"detail\"]).get(\"rejected\")\n"
    "            )\n",
    "            # T223: a receipt that rejected rows is no proof these bytes were fully read.\n"
    "            and not (endpoint in _REREAD_ENDPOINTS and json.loads(row[\"detail\"]).get(\"rejected\"))\n")
sub("stats_storage.py", "def _record_duplicate(", "_REREAD_ENDPOINTS = frozenset({\"statistics\", \"events\", \"lineups\", \"players\"})\nREREAD_REASON = \"解析规则更新后重读\"\n\n\ndef _record_duplicate(")
# R1（成批跑时的索引）
sub("stats_audit.py",
    "        if not (endpoint in {\"lineups\", \"players\"} and detail.get(\"rejected\")) and (",
    "        if not (\n            endpoint in {\"statistics\", \"events\", \"lineups\", \"players\"} and detail.get(\"rejected\")\n        ) and (")
# R2：同一份字节以前有过一张「有行被挡」的回执，这次的回执换一个 reason 记下
sub("stats_storage.py",
    "                reason=\"无半场数据\" if half and not rows else \"\",\n",
    "                reason=\"无半场数据\"\n                if half and not rows\n                else REREAD_REASON\n                if _reread(audit, fixture_id, endpoint, meta)\n                else \"\",\n")
sub("stats_storage.py", "_REREAD_ENDPOINTS = frozenset(",
    "def _reread(audit, provider_fixture_id, endpoint, metadata):\n"
    "    return any(\n"
    "        row[\"provider_fixture_id\"] == str(provider_fixture_id)\n"
    "        and row[\"endpoint\"] == endpoint\n"
    "        and row[\"raw_sha256\"] == metadata[\"raw_sha256\"]\n"
    "        and row[\"outcome\"] == \"ingested\"\n"
    "        and not row[\"record_key\"]\n"
    "        and not row[\"reason\"]\n"
    "        and json.loads(row[\"detail\"]).get(\"rejected\")\n"
    "        for row in read_audit(audit)\n"
    "    )\n\n\n_REREAD_ENDPOINTS = frozenset(")
print("ok")
