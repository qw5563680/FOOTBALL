"""目录原件里起止日期明显写坏的季（start 空、早于 1990 或晚于 2100），标明这个赛事登记没登记、这一季标没标当季。只读、断网。
用法 bad_dates.py <apif-raw.json>"""
import json, sys
from zucai.league_registry import load_registry
reg = load_registry()["providers"]["apif"]
for r in json.load(open(sys.argv[1], encoding="utf-8"))["response"]:
    for s in r["seasons"]:
        st = s.get("start")
        if not st or st > "2100" or st < "1990":
            code = str(r["league"]["id"]); e = reg.get(code)
            print(code, "|", r["league"]["name"], "|", r["country"]["name"], "|", s["year"], st, "~", s.get("end"), "| 当季" if s.get("current") else "| -",
                  "| 已登记：" + str(e.get("status")) + "／" + str(e.get("mode")) + "／每天采=" + str(e.get("daily")) if e else "| 没登记")
