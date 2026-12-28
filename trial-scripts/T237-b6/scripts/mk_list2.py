"""队名大单的第二份：编号已经有正式名字的球队，在自己国家的联赛、杯赛里也认作同一支。只读、断网。
用法：python3 -I mk_list2.py <rows.json> <正式名现在就有的清单 teams.jsonl> <out.md>；写完把贴文读回来，和 rows.json 逐组比。"""
import collections, json, re, sys
rp, tp, out = sys.argv[1:4]
R = json.load(open(rp, encoding="utf-8")); have = {json.loads(l)[1] for l in open(tp, encoding="utf-8")}
bad = {("503", "1137"), ("501", "10478")}
drop = [r for r in R if (str(r["code"]), r["number"]) in bad]; R = [r for r in R if r not in drop]; print("接口记错、不登记的", [(r["code"], r["number"], r["matches"]) for r in drop])
ZH = {"Argentina": "阿根廷", "Armenia": "亚美尼亚", "Austria": "奥地利", "Azerbaijan": "阿塞拜疆", "Bahrain": "巴林", "Belgium": "比利时", "Bolivia": "玻利维亚", "Bosnia": "波黑", "Brazil": "巴西", "Bulgaria": "保加利亚", "Chile": "智利", "Colombia": "哥伦比亚", "Croatia": "克罗地亚", "Cyprus": "塞浦路斯", "Czech-Republic": "捷克", "Ecuador": "厄瓜多尔", "England": "英格兰", "Finland": "芬兰", "France": "法国", "Greece": "希腊", "Hungary": "匈牙利", "Iceland": "冰岛", "India": "印度", "Indonesia": "印尼", "Iran": "伊朗", "Iraq": "伊拉克", "Ireland": "爱尔兰", "Israel": "以色列", "Italy": "意大利", "Japan": "日本", "Jordan": "约旦", "Kazakhstan": "哈萨克斯坦", "Malaysia": "马来西亚", "Malta": "马耳他", "Mexico": "墨西哥", "Norway": "挪威", "Paraguay": "巴拉圭", "Peru": "秘鲁", "Philippines": "菲律宾", "Poland": "波兰", "Portugal": "葡萄牙", "Qatar": "卡塔尔", "Romania": "罗马尼亚", "Russia": "俄罗斯", "Saudi-Arabia": "沙特", "Scotland": "苏格兰", "Serbia": "塞尔维亚", "Singapore": "新加坡", "Slovakia": "斯洛伐克", "Slovenia": "斯洛文尼亚", "South-Africa": "南非", "Spain": "西班牙", "Sweden": "瑞典", "Switzerland": "瑞士", "Tajikistan": "塔吉克斯坦", "Thailand": "泰国", "Turkey": "土耳其", "Turkmenistan": "土库曼斯坦", "Ukraine": "乌克兰", "United-Arab-Emirates": "阿联酋", "Uruguay": "乌拉圭", "Uzbekistan": "乌兹别克斯坦", "Venezuela": "委内瑞拉", "Vietnam": "越南", "Wales": "威尔士", "Albania": "阿尔巴尼亚", "Andorra": "安道尔", "Belarus": "白俄罗斯", "Cambodia": "柬埔寨", "Canada": "加拿大", "Costa-Rica": "哥斯达黎加", "Denmark": "丹麦", "Egypt": "埃及", "Estonia": "爱沙尼亚", "Faroe-Islands": "法罗群岛", "Georgia": "格鲁吉亚", "Gibraltar": "直布罗陀", "Hong-Kong": "中国香港", "Kosovo": "科索沃", "Kuwait": "科威特", "Latvia": "拉脱维亚", "Lithuania": "立陶宛", "Luxembourg": "卢森堡", "Macedonia": "北马其顿", "Moldova": "摩尔多瓦", "Montenegro": "黑山", "Morocco": "摩洛哥", "Netherlands": "荷兰", "New-Zealand": "新西兰", "Northern-Ireland": "北爱尔兰", "Tunisia": "突尼斯", "Germany": "德国", "USA": "美国", "Lebanon": "黎巴嫩", "Kyrgyzstan": "吉尔吉斯斯坦", "Myanmar": "缅甸", "Oman": "阿曼", "Panama": "巴拿马", "Honduras": "洪都拉斯", "Guatemala": "危地马拉", "Jamaica": "牙买加", "Trinidad-And-Tobago": "特立尼达", "San-Marino": "圣马力诺", "Dominican-Republic": "多米尼加", "Haiti": "海地", "Nicaragua": "尼加拉瓜", "El-Salvador": "萨尔瓦多", "South-Korea": "韩国", "China": "中国", "Australia": "澳大利亚", "Algeria": "阿尔及利亚"}
miss = sorted({r["country"] for r in R} - set(ZH)); print("没有中文国名的", miss)
comp = {}; club = {}
for r in R:
    assert len(r["canonical"]) == 1, r
    comp[str(r["code"])] = (r["country"], r["comp"], r["kind"], r["batch"])
    k = (r["country"], r["number"]); c = club.setdefault(k, dict(name=r["canonical"][0], eng=(r["eng"] or [""])[0], codes=[])); c["codes"].append(str(r["code"])); assert c["name"] == r["canonical"][0]
by = collections.defaultdict(list)
for (co, n), c in club.items(): by[co].append((n, c))
order = sorted(by, key=lambda co: (-len(by[co]), ZH.get(co, co)))
L = []
for co in order:
    cs = sorted([c for c in comp if comp[c][0] == co], key=int)
    L.append(f"**{ZH.get(co, co)}**（{'；'.join(f'{c}＝{comp[c][1]}' + ('' if comp[c][2] == '联赛' else '〔杯〕') + ('' if comp[c][3] == 1 else '〔二批〕') for c in cs)}）")
    L.append("- " + "；".join(f"{'' if c['name'] in have else '＊'}{c['name']} {n}〔{c['eng']}〕{'、'.join(sorted(c['codes'], key=int))}" for n, c in sorted(by[co], key=lambda x: int(x[0]))))
body = "\n".join(L); print("球队", len(club), "编号", len({n for _, n in club}), "组", len(R), "国家", len(by), "带＊", sum(c["name"] not in have for c in club.values()), "字数", len(body))
open(out, "w", encoding="utf-8").write(body + "\n")
back = set()
for a, b in zip(body.split("\n")[::2], body.split("\n")[1::2]):
    for one in b[2:].split("；"):
        m = re.fullmatch(r"＊?(.+?) (\d+)〔(.*)〕([\d、]+)", one); assert m, one
        for c in m.group(4).split("、"): back.add((c, m.group(2), m.group(1)))
want = {(str(r["code"]), r["number"], r["canonical"][0]) for r in R}; print("读回来一样" if back == want else ("不一样", len(back ^ want), sorted(back ^ want)[:5]))
