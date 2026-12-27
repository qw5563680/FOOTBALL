"""写 T243 时试的：集合的先后会不会随种子变。只导入、不联网、不读库。"""
import json
from zucai import absences
from zucai.predict.goal_pricing import daily, t164_daily

page = {"collected_utc": "t", "raw_sha256": "s", "raw_location": "l"}
evidence = {key: page[key] for key in absences.APIF_EVIDENCE}
fields = set(daily._FORECAST_VALUES) | {"half_share", "half_share_reason_code", *t164_daily._EVIDENCE}
print(json.dumps({"evidence_keys": list(evidence), "fields_first6": list(fields)[:6], "fields_n": len(fields)}, ensure_ascii=False))
