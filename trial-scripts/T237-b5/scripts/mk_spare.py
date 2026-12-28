"""T237-3 补充五第 3 条：编号记错、可是那个编号今天还没有正式名字的比赛。写成和排除清单同一个格式的「备用」条目：
哪天有人要给这个编号批名字，先把它的那一条放进排除清单；「改挂」那张单也从这份底稿取证据。只写文件，不带审批字段。
用法：python3 -I mk_spare.py <orig 文件，逗号隔开> <feed_manifest.json> <数据提交号> <out.json>"""
import hashlib, importlib.util, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); src = m.source
origs, fm, commit, outp = sys.argv[1:5]
raw = {}
for p in origs.split(','): raw.update(json.load(open(p, encoding='utf-8')))
manifest = hashlib.sha256(open(fm, 'rb').read()).hexdigest()
OLIV = '接口有两个 Oliveirense：233 是奥利韦拉-迪阿泽梅伊斯的 UD Oliveirense（Estádio Carlos Osório），28445 是圣玛丽亚-迪奥利韦拉的 AD Oliveirense（Estádio de Ribes）；2016 到 2019 这四届葡萄牙杯，接口把两家整个写反了，2020 年起是对的。'
PT = [src('2016–17_Taça_de_Portugal', '第一轮到第三轮：AD Oliveirense 和 UD Oliveirense 各自的比赛', [399, 413, 684, 815, 1294, 1303]), src('2017–18_Taça_de_Portugal', 'AD Oliveirense 第一轮到第四轮，UD Oliveirense 第二轮', [192, 414, 983, 1474, 1742]),
      src('2018–19_Taça_de_Portugal', '第一轮 Amarante 6–0 AD Oliveirense', [526, 1924]), src('2019–20_Taça_de_Portugal', 'AD Oliveirense 第一轮到第三轮，UD Oliveirense 第二轮在莱萨', [576, 1680, 1841, 2449]), src('dn1617.html', '2016–17 那一届的全部赛果（葡萄牙《新闻日报》）')]
CC = [src('2015–16_CONCACAF_Champions_League_group_stage', 'D 组：LA Galaxy（USA）、Central（TRI）、Comunicaciones（GUA）', [361, 376, 389, 391, 404, 406, 419, 434])]
R = [
    ('葡萄牙杯', '233', '212888,212850,212803,212731,212698,212650,212613,212589,237373,244054,246007', '接口编号 233（UD Oliveirense）在葡萄牙杯 2016 到 2019 四届的 11 场是 AD Oliveirense（圣玛丽亚-迪奥利韦拉）', '28445 AD Oliveirense', PT, OLIV),
    ('葡萄牙杯', '28445', '212898,212855,212664,244076', '接口编号 28445（AD Oliveirense）在葡萄牙杯 2016 到 2019 四届的 4 场是 UD Oliveirense', '233 UD Oliveirense', PT, OLIV + 'apif:212855 存的 4:5 是点球比分，正赛 1–1。'),
    ('英足总杯', '1345', '644656', '接口编号 1345（切斯特菲尔德）在英足总杯名下的这 1 场是 Stockport County', '4686 Stockport County', [src('2020–21_FA_Cup', '第一轮 Rochdale 1–2 Stockport County。抽签时本来是切斯特菲尔德，它在资格赛用了不合资格的球员，那场重赛，第一轮换成 Stockport County 去踢', [154, 276])], ''),
    ('亚冠精英', '2937', '254014,253922,253937,253953,253963,253978,253993,253772,253789,253812,253821,253845,253860,253627,253644,253669,253676,253699,253717,253621,253622', '接口编号 2937（沙特麦加的 Al Wehda）在亚冠精英 2017、2018、2019 三届的 21 场是阿联酋阿布扎比的 Al Wahda', '2875 Al Wahda FC',
     [src('2017_AFC_Champions_League_qualifying_play-offs', '附加赛 2017-02-07 Al-Wahda（UAE）3–0 Al-Wehdat'), src('2017_AFC_Champions_League_group_stage', 'Al-Wahda（UAE）小组赛 6 场', [940, 956, 992, 1044, 1072, 1114]), src('2018_AFC_Champions_League_group_stage', 'Al-Wahda（UAE）小组赛 6 场', [433, 483, 504, 552, 585, 606]),
      src('2019_AFC_Champions_League_group_stage', 'Al-Wahda（UAE）小组赛 6 场', [361, 412, 433, 483, 501, 556]), src('2019_AFC_Champions_League_knockout_stage', '十六强 Al-Nassr 对 Al-Wahda（UAE）两回合', [307, 321])],
     '主场都在阿布扎比（Al Nahyan Stadium、Zayed Sports City）。2021 年附加赛那 1 场（apif:663720）真的是麦加的 Al-Wehda，不在里面。'),
    ('亚冠乙', '843', '254188,254206,254221,254243,254262,254280', '接口编号 843（中超的天津）在亚冠乙名下的 6 场是柬埔寨的 Nagaworld（2019 年小组赛）', None, [src('2019_AFC_Cup_group_stage', 'F 组 Nagaworld（CAM）的 6 场', [1215, 1235, 1268, 1323, 1342, 1399])], '主场在金边的国家奥林匹克体育场。没有找到接口给它的另一个编号。'),
    ('欧罗巴', '593', '541213,541214,350530,350531,350452,350453,78986,78978,606575', '接口编号 593 在欧罗巴名下的 9 场是直布罗陀的 Europa；593 在西国王杯名下的是巴塞罗那的 CE Europa，那才是它', '10125 Europa',
     [src('Europa_F.C.', '直布罗陀 Europa 的欧战成绩表：2015–16 对布拉迪斯拉发 0–6、0–3；2016–17 对 Pyunik 2–0、1–2，对 AIK 0–1、0–1；2018–19 对普里什蒂纳 1–1、0–5；2020–21 对佐加顿斯 1–2', [114, 124, 131, 146, 175])],
     '主场都在直布罗陀的 Victoria Stadium。要给西国王杯／593 批名字（2027-01-07 有 Europa 对皇马），先把这一条放进排除清单。'),
    ('中北美冠', '2210', '253555,253594,253595,253581', '接口编号 2210（巴西的 Central SC）在中北美冠名下的 4 场是特立尼达和多巴哥的 Central FC', '8005 Central', CC, '主场在西班牙港的 Hasely Crawford Stadium。'),
    ('中北美冠', '8008', '253593,253594,253595,253596', '接口编号 8008（阿根廷的 Comunicaciones）在中北美冠名下的 4 场是危地马拉的 CSD Comunicaciones', '3658 Comunicaciones', CC, '主场在危地马拉城。2020 年以后的中北美冠，接口已经用 3658。'),
    ('亚冠乙', '4217', '324093,324094,293129,293130', '接口编号 4217（乌兹别克的 Neftchi Fergana）在亚冠乙 2020 年资格赛名下的 4 场是吉尔吉斯的 Neftchi Kochkor-Ata', '12240 Neftchi', [src('2020_AFC_Cup_qualifying_play-offs', '中亚区：Neftchi Kochkor-Ata（KGZ）对 Ahal（对手没来，不战而胜）、对 Khujand 1–0、0–3', [320, 329, 337, 353, 444, 500, 518])], '主场在贾拉拉巴德。apif:293129、apif:293130 没踢。'),
    ('法国杯', '3045', '527002,121914,121560', '接口编号 3045（萨尔瓦多的 Dragón）在法国杯名下的 3 场是塔希提的 AS Dragon', '21310 AS Dragon', [src('2013–14_Coupe_de_France', '第七轮 AS Dragon（法属波利尼西亚）0–1 ASM Belfort', [77]), src('2016–17_Coupe_de_France', '第七轮客场对 Avranches', [280, 412]), src('2018–19_Coupe_de_France', '第七轮客场对凡尔赛', [384, 537])], ''),
    ('日天皇杯', '756', '413048', '接口编号 756（Thespa 草津／群马的一队）在日天皇杯名下的这 1 场是它的业余队 草津 Challengers', '11430 Kusatsu Challengers', [src("2013_Emperor's_Cup", '第一轮', [440])], ''),
    ('日天皇杯', '315', '413035', '接口编号 315（枥木SC）在日天皇杯名下的这 1 场是栃木 Uva', '10413 Tochigi Uva', [src("2013_Emperor's_Cup", '第一轮', [457])], ''),
    ('韩国杯', '2756', '841826', '接口编号 2756（水原FC）在韩国杯名下的这 1 场是第五级的水原市队', None, [src('2022_Korean_FA_Cup', '第一轮', [116])], '没有找到接口给它的另一个编号。'),
]
out = []
for lg, pid, ms, reason, own, sources, note in R:
    ids = ['apif:' + x for x in ms.split(',')]; groups = {}
    for k in ids:
        x = raw[k]; g = groups.setdefault(x['raw_path'], dict(kind='archived_fixtures', raw_path=x['raw_path'], raw_sha256=x['raw_sha256'], request=x['request'], fixtures=[]))
        f = dict(match_id=k, kickoff_utc=x['kickoff_utc'], round=x['round'], status=x['status'], home=x['home'], away=x['away'], goals=x['goals'], venue=x['venue'])
        assert pid in (x['home'].split(' ')[0], x['away'].split(' ')[0]), (k, pid)
        for t in ('extratime', 'penalty'):
            if any(v is not None for v in x[t]): f[t] = x[t]
        g['fixtures'].append(f)
    ev = [dict(kind='archive_snapshot', data_branch_commit=commit, feed_manifest_sha256=manifest, note='比赛全部出自数据分支这一版里的接口原件（断网读取，零请求）；比赛编号、原件路径和哈希可逐条复查。')]
    ev += groups.values(); ev += [dict(kind='public_source', **s) for s in sources]
    if own: ev.append(dict(kind='provider_separate_id', team=own, note='接口另有这个编号，是真正踢这几场的那支队。'))
    if note: ev.append(dict(kind='reviewer_note', note=note))
    out.append(dict(league=lg, team_id=pid, match_ids=sorted(ids, key=lambda x: int(x[5:])), reason=reason, evidence=ev))
body = json.dumps(out, ensure_ascii=False, indent=2) + '\n'
open(outp, 'w', encoding='utf-8').write(body)
print('条', len(out), '场', sum(len(x['match_ids']) for x in out), '不重复', len({i for x in out for i in x['match_ids']}), '字节', len(body.encode()), 'sha256', hashlib.sha256(body.encode()).hexdigest())
