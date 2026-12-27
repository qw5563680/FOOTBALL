import json, sys
rows = json.load(open(sys.argv[1], encoding="utf-8"))
ZH = {"也门": "Yemen", "朝鲜": "North Korea", "马来西亚": "Malaysia", "沙特": "Saudi Arabia", "科威特": "Kuwait", "韩国": "South Korea", "瓦萨": "VPS (Vaasa)", "林肯红色小鬼": "Lincoln Red Imps",
      "罗马尼亚": "Romania", "挪威": "Norway", "瑞士": "Switzerland", "乌克兰": "Ukraine", "比利亚雷": "Villarreal", "热刺": "Tottenham Hotspur", "雷恩": "Rennes", "南锡": "Nancy", "意大利": "Italy", "阿根廷": "Argentina", "马尔代夫": "Maldives"}
LG = {"芬超": "Veikkausliiga (Finland)", "世预赛亚洲区": "FIFA World Cup qualification (AFC)", "欧罗巴": "UEFA Europa League (incl. qualifying)", "荷兰杯": "KNVB Beker", "瑞典超甲": "Superettan (Sweden)",
      "非洲杯": "Africa Cup of Nations (incl. qualification)", "瑞典杯": "Svenska Cupen", "西国王杯": "Copa del Rey", "俄超": "Russian Premier League", "意大利杯": "Coppa Italia", "欧锦赛21": "UEFA U21 Championship qualifying",
      "欧国联": "UEFA Nations League", "欧协联": "UEFA Conference League (incl. qualifying)", "国际友谊赛": "International friendly", "挪威杯": "Norwegian Cup", "法乙": "Ligue 2", "葡萄牙杯": "Taça de Portugal",
      "中超": "Chinese Super League", "挪甲": "Norwegian First Division (incl. play-offs)", "法国杯": "Coupe de France"}
out = ["| no | date (UTC) | competition | home | stored score (home:away) | away |", "|---|---|---|---|---|---|"]
for i, r in enumerate(rows, 1):
    h = r.get("home_en") or ZH[r["home"]] if (r.get("home_en") or r["home"] in ZH) else r["home"]; a = r.get("away_en") or ZH.get(r["away"], r["away"])
    out.append("| %d | %s | %s | %s | %s | %s |" % (i, r["date"], LG[r["league"]], h, r["score"], a))
open(sys.argv[2], "w", encoding="utf-8").write("\n".join(out) + "\n"); print(len(rows), "ok"); print("\n".join(out[2:6]))
