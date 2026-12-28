"""同一个国家、英文名一样、接口给了两个以上编号的 24 组：逐组的结论。出 JSON（存底）和一张表（进单子）。只读存档，不改对照表。
用法：python3 -I mk24.py <two/groups.json> <out.json> <out.md>"""
import hashlib, json, sys
G = json.load(open(sys.argv[1], encoding='utf-8'))
W = 'https://en.wikipedia.org/wiki/'
SAME, DIFF, WRONG = '同一支，接口换过编号', '不是同一支', '编号记错'
R = [  # 国家, 中文说法, 编号, 结论, 理由, 公开出处
    ('England', 'Croydon Athletic', (8667, 12059), SAME, '2025–26 足总杯 08-16 用 8667 赢球，下一轮 08-30 换成 12059；以前叫 AFC Croydon Athletic，2012 年由老 Croydon Athletic 的球迷建的', [W + 'AFC_Croydon_Athletic']),
    ('England', 'Farsley Celtic', (8652, 10158), SAME, '2014 年以前 8652、2015 年起 10158，主场都是 Throstle Nest', []),
    ('England', 'Highgate United', (8825, 14429), SAME, '2019 年以前 8825、2020 年起 14429，主场都是 The Coppice', []),
    ('England', 'AFC Rushden & Diamonds', (12073, 7691), SAME, '老的 Rushden & Diamonds 2011 年解散；12073 名下 2013、2014 两届是新队 AFC Rushden & Diamonds 的比赛，2015 年起用 7691', [W + 'AFC_Rushden_%26_Diamonds']),
    ('England', 'St Blazey', (12112, 28344), SAME, '2025 年以前 12112、2026 年 28344，康沃尔的同一家', []),
    ('England', 'AFC Whyteleafe', (24354, 7262), SAME, '2025–26 足总杯 08-16 用 24354 赢球，下一轮换成 7262；7262 在 2021 年以前是老的 Whyteleafe FC（2021 年解散，AFC Whyteleafe 是接着建的），主场都是 Church Road', [W + 'AFC_Whyteleafe', W + 'Whyteleafe_F.C.']),
    ('France', 'Dinan-Léhon', (13645, 9275), SAME, '2014 年 13645、2019 年起 9275，主场都是 Stade du Clos Gastel', []),
    ('France', 'Frontignan', (13587, 3265), SAME, '2015 年 13587、2016 年起 3265，主场都是 Complexe Sportif Lucien Jean', []),
    ('France', 'Valence', (13791, 25355), SAME, '2011 年 13791、2024 年 25355，主场都是 Stade Georges-Pompidou；中间 2014 年破产、马上重建', [W + 'Olympique_de_Valence']),
    ('France', 'Vierzon', (3242, 19617), SAME, '2021 年以前 3242、2022 年起 19617，主场都是 Stade de Brouhot', [W + 'Vierzon_FC']),
    ('Italy', 'Monopoli', (1582, 10138), SAME, '2018 年 1582、2019 年起 10138，主场都是 Stadio Vito Simone Veneziani', []),
    ('Portugal', 'Mação', (10144, 4767), SAME, '2017 年 10144、2018 年起 4767，参赛的只有这一家 Mação；两边都没有主场比赛可比', []),
    ('Spain', 'Calahorra', (5252, 9581), SAME, '2018 年 5252、2020 年起 9581，主场都是 La Planilla', [W + 'CD_Calahorra']),
    ('Brazil', 'São Francisco', (1219, 10855), DIFF, '1219 踢帕拉州联赛，10855 踢阿克里州联赛', []),
    ('England', 'Bury', (1344, 17021), DIFF, '17021 是 2019 年老 Bury 被除名以后球迷建的 Bury AFC，2022、2023 两届主场在 Radcliffe；2023 年并回老 Bury，之后只有 1344', [W + 'Bury_A.F.C.']),
    ('England', 'Millbrook', (14416, 24342), DIFF, '14416 在康沃尔（Jenkins Park），24342 在南安普敦（Test Park）', []),
    ('Portugal', 'Vasco da Gama', (4818, 13164), DIFF, '4818 在维迪盖拉，13164 在锡尼什', []),
    ('Spain', 'Móstoles', (9712, 15351), DIFF, '9712 是 CD Móstoles URJC，15351 是 Móstoles CF，两家共用 El Soto 球场', ['https://rfef.es/es/noticias/oficial-horarios-eliminatoria-previa-del-campeonato-espana-copa-sm-rey']),
    ('Sweden', 'Assyriska', (2169, 6656, 12595), DIFF, '2169 在南泰利耶（FF），6656 在哥德堡（BK），12595 在北雪平（IF）', []),
    ('Sweden', 'Karlstad', (6684, 11659), DIFF, '6684 是 Karlstad BK，2019 年底和 Carlstad United 合并，新队 IF Karlstad 是 11659', [W + 'IF_Karlstad_Fotboll', 'https://fotbolldirekt.se/andra-turneringar/karlstad/']),
    ('Sweden', 'Umeå', (6705, 11662), DIFF, '6705 是 Umeå FC、11662 是 Umeå FF，2026 年两家各踢各的联赛', []),
    ('France', 'Diables Noirs', (3170, 20600), WRONG, '3170 是刚果的 CS Diables Noirs；法国杯名下的 2 场是马约特的 Diables Noirs de Combani（20600）', [W + '2017–18_Coupe_de_France', 'https://www.mayottehebdo.com/actualite/sport/les-diables-noirs-de-combani-prets-a-defier-lhistoire/']),
    ('France', 'AS Dragon', (3045, 21310), WRONG, '3045 是萨尔瓦多的 Dragón；法国杯名下的 3 场是塔希提的 AS Dragon（21310）', [W + 'A.S._Dragon']),
    ('Norway', 'IL Express', (12452, 28538), WRONG, '12452 是乌干达的 Express FC；挪威杯名下的 2 场是费维克的 IL Express（28538）', [W + '2021_Norwegian_Football_Cup', W + '2022_Norwegian_Football_Cup']),
]
out = []
for ct, name, ids, verdict, why, urls in R:
    g = next(x for x in G if x['country'] == ct and {i['id'] for i in x['ids']} >= set(ids))
    by = {i['id']: i for i in g['ids']}
    out.append(dict(country=ct, name=name, verdict=verdict, reason=why, public_urls=urls,
                    ids=[dict(provider_team_id=i, names=list(by[i]['names']), matches=by[i]['n'], first=by[i]['first'], last=by[i]['last'], seasons=by[i]['seasons'], home_grounds=by[i]['home']) for i in ids]))
body = json.dumps(out, ensure_ascii=False, indent=2) + '\n'; open(sys.argv[2], 'w', encoding='utf-8').write(body)
CN = dict(England='英格兰', France='法国', Italy='意大利', Portugal='葡萄牙', Spain='西班牙', Brazil='巴西', Sweden='瑞典', Norway='挪威')
rows = ['| 国家 | 名字 | 编号 | 结论 | 凭什么 |', '|---|---|---|---|---|']
for o in out: rows.append('| %s | %s | %s | %s | %s |' % (CN[o['country']], o['name'], '、'.join(str(i['provider_team_id']) for i in o['ids']), o['verdict'], o['reason']))
open(sys.argv[3], 'w', encoding='utf-8').write('\n'.join(rows) + '\n')
import collections
print(len(out), collections.Counter(o['verdict'] for o in out), len(body.encode()), hashlib.sha256(body.encode()).hexdigest())
