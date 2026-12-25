import sys
s = open(sys.argv[1], encoding="utf-8").read()
pairs = [
 ("from zucai.stats_finished_fixtures import endpoint_view\n", "from zucai.stats_finished_fixtures import endpoint_view\nfrom zucai.stats_probe import _detail_payload\n"),
 ("        rejected, skipped = [], []\n", "        gate = _detail_payload(\"fixtures/\" + ep, json.loads(payload)[\"response\"], {})\n        c[(ep, \"结构检查\", gate)] += 1\n        rejected, skipped = [], []\n"),
 ("res[key] = dict(ok=True, ep=ep,", "res[key] = dict(ok=True, gate=list(gate), ep=ep,"),
]
for a, b in pairs:
    assert s.count(a) == 1, a[:40]; s = s.replace(a, b)
open(sys.argv[2], "w", encoding="utf-8").write(s); print("ok")
