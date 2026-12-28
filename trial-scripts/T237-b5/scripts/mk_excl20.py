"""T237-3：接口把别的球队的比赛记在一支正式球队的编号下，逐场登记排除的条目草稿（格式照主干 data/api_football/identity_exclusions.json）。
原件字段取 orig_wrong*.json（数据分支的存档原件，哈希对过），公开网页取存下来的原文。只写文件，不带审批字段。
用法：python3 -I mk_excl20.py <orig 文件，逗号隔开> <feed_manifest.json> <数据提交号> <out.json>"""
import hashlib, importlib.util, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); src = m.source
origs, fm, commit, outp = sys.argv[1:5]
raw = {}
for p in origs.split(','): raw.update(json.load(open(p, encoding='utf-8')))
manifest = hashlib.sha256(open(fm, 'rb').read()).hexdigest()
FOLLOW = '只是先不让它并进正式球队：这些比赛留在临时身份名下，对手那边也跟着留。以后另出任务单，把它们改记到真正踢球的那支队，改完把这一条拿掉。'
R = [
    ('葡萄牙杯', '221', '794065', '接口编号 221 在葡萄牙杯名下混进了 1 场 CF Os Belenenses（第四级）的第二轮比赛，不是葡超的 Belenenses（B-SAD，那一季从第三轮打起）', '17692 Belenenses',
     [src('2021–22_Taça_de_Portugal', '第二轮 2021-09-25 Belenenses (4) 5–3 Pêro Pinheiro (4)；第三轮 10-15 Belenenses (4) 0–4 Sporting CP，10-16 Berço 1–2 Belenenses SAD (1)——葡超那支从第三轮打起，两家同一轮各踢各的', [1757, 2024, 2089])],
     '接口自己把第四级这支的第三轮（apif:801203）记在 17692 名下，葡超那支的第三轮（apif:801211）记在 221 名下。'),
    ('亚冠乙', '2992', '254183,254200,254225,254236,254257,254277', '接口编号 2992 在亚冠乙名下的 6 场全是巴林的 Al-Najma（2019 年小组赛），不是沙特的欧奈纳伊（Al Najma，布赖代那一带）', None,
     [src('2019_AFC_Cup_group_stage', 'B 组 Al-Najma (BHR)：02-25 1–1 Al-Jazeera、03-11 Al-Ittihad 1–2、04-02 0–1 Al-Kuwait、04-15 Al-Kuwait 2–1、04-30 Al-Jazeera 3–0、05-14 2–1 Al-Ittihad', [384, 401, 452, 484, 502, 535])],
     '主场是巴林国家体育场（Riffa）；2992 在沙职的主场在布赖代、欧奈宰。没有找到接口给巴林这支的另一个编号。'),
    ('亚冠精英', '2939', '254058,254075,254092,254115,254129,254146,254043,254044,254035,254036', '接口编号 2939 在亚冠精英名下混进了阿联酋迪拜 Al-Nasr 2016 年的 10 场，不是沙特的利雅胜利（Al-Nassr）', '2878 Al Nasr',
     [src('2016_AFC_Champions_League_group_stage', 'A 组是阿联酋的 Al-Nasr（6 场），B 组是沙特的 Al-Nassr（6 场）', [186, 201, 244, 273, 288, 335, 407]),
      src('2016_AFC_Champions_League_knockout_stage', '十六强对 Tractor Sazi、八强对 El Jaish 的都是阿联酋的 Al-Nasr', [312, 326, 585, 600])],
     '主场是迪拜的 Al Maktoum Stadium。apif:254058、apif:254129、apif:254146 当时因为「三小时内同队有多个来源比赛」没收进库，也一起登记，免得以后收进来又混上。'),
    ('亚冠乙', '211', '254582,254585,254337,254353,254371,254392,254409,254425', '接口编号 211 在亚冠乙名下的 8 场是澳门本菲卡（Benfica de Macau），不是葡超的本菲卡', None,
     [src('2018_AFC_Cup_group_stage', 'I 组 Benfica de Macau (MAC) 的 6 场', [1845, 1863, 1922, 1955, 1987, 2024])],
     '国别那一关本来就挡着（葡萄牙的队不会踢亚足联的赛事），登记下来是让清单上有结论。T119 第 19–21 行 2026-12-05 已经查出这一个。没有找到另一个编号。'),
    ('亚冠乙', '532', '254567,254568,254577,254578', '接口编号 532 在亚冠乙名下的 4 场是马尔代夫的 Club Valencia，不是西甲的巴伦西亚', '16961 Club Valencia',
     [src('2017_AFC_Cup_qualifying_play-offs', 'Club Valencia (MDV) 的 4 场：01-31、02-07 对 Thimphu City，02-21、02-28 对 Mohun Bagan', [316, 330, 447, 463])],
     '国别那一关本来就挡着，登记下来是让清单上有结论。T119 第 19–21 行已经查出这一个。'),
    ('法国杯', '196', '526824', '接口编号 196 在法国杯名下的 1 场是留尼汪的 AS Excelsior（圣约瑟夫），不是荷兰鹿特丹的 SBV精英', '3174 Excelsior St-Joseph',
     [src('2014–15_Coupe_de_France', '第七轮 AS Excelsior (Réunion) 0–2 US Concarneau (4)', [276])],
     '国别那一关本来就挡着，登记下来是让清单上有结论。T119 第 19–21 行已经查出这一个。'),
    ('国际友谊赛', '10177', '1642997,1643012', '接口编号 10177（韩国 U23，竞彩叫「韩国亚」）在国际友谊赛名下混进了 2 场韩国 U21（备战 2028 年奥运的另一支队）客场对澳大利亚的比赛；同一天亚运队在日本踢亚运会决赛', '23540 Korea Republic U21',
     [src('isp_0911.html', '日刊体育 2026-09-11：U-21 国家队（金恩中带队，备战 2028 年洛杉矶奥运）10 月去澳大利亚高斯福德的 Polytec 球场和澳大利亚 U-21 踢两场'),
      src('topstar_16279297.html', '金恩中带的 U-21 上个月澳大利亚客场两连战 1 胜 1 平，这个月又和墨西哥踢了两场 0-0'),
      src('fa_olyroos_g2.html', '澳大利亚足协：第一场（星期六，2026-10-03）韩国 2-1 赢，第二场也在高斯福德')],
     '亚运会男足决赛 apif:1643349（韩国 U23 1–0 日本 U23）是 2026-10-03T10:30Z，和 apif:1642997 只隔 5.5 小时，两支队在两个国家。接口 11 月那两场对墨西哥记在 23540（韩国 U21）名下。'),
]
FR = [('64', '1189529', 'Hull City（赫尔城）'), ('1605', '1583636', 'Los Angeles Galaxy（洛城银河）'), ('1612', '1550834', 'Minnesota United FC（明尼苏达）'), ('1615', '1546510', 'DC United（华盛顿）'),
      ('1616', '1583641', 'Los Angeles FC（洛杉矶）'), ('2523', '1035601', 'Johor Darul Takzim FC（柔佛）'), ('2746', '1583651', 'Gangwon FC（江原）'), ('4220', '1514457,1514458', 'Pakhtakor（棉农）')]
for pid, ms, nm in FR:
    n = len(ms.split(','))
    R.append(('国际友谊赛', pid, ms, '接口把俱乐部 %s 的 %d 场友谊赛放在「国际友谊赛」（国家队的赛事）里；球队没认错，是赛事放错了' % (nm, n), None, [],
              '给它在「国际友谊赛」批一条对照会弄坏它在杯赛里的那一份（审查窗口 12-26 试过：`identity_clubs.py` 报「来源对照与已批准球队类别冲突」），所以按场登记，见 T237 第三部分第 3 条。'))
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
    ev += groups.values()
    ev += [dict(kind='public_source', **s) for s in sources]
    if own: ev.append(dict(kind='provider_separate_id', team=own, note='接口另有这个编号，是真正踢这几场的那支队。'))
    ev.append(dict(kind='reviewer_note', note=note))
    if own or lg != '国际友谊赛': ev.append(dict(kind='known_gap_and_follow_up', note=FOLLOW))
    out.append(dict(league=lg, team_id=pid, match_ids=sorted(ids, key=lambda x: int(x[5:])), reason=reason, evidence=ev))
body = json.dumps(out, ensure_ascii=False, indent=2) + '\n'
open(outp, 'w', encoding='utf-8').write(body)
print('条', len(out), '场', sum(len(x['match_ids']) for x in out), '字节', len(body.encode()), 'sha256', hashlib.sha256(body.encode()).hexdigest())
for x in out: print(' ', x['league'], x['team_id'], len(x['match_ids']), x['reason'])
