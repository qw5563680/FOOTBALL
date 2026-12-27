"""T237-3：「要人看」的杯赛组里查清楚是同一支的 14 组，批准条目草稿。事实取 facts20.json（现数的），公开网页取存下来的原文。只写文件。
用法：python3 -I mk20.py <facts20.json> <认队清单 csv> <feed_manifest.json> <数据提交号> <out.json>"""
import hashlib, importlib.util, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); src = m.source
fp, revp, fm, commit, outp = sys.argv[1:6]
facts = {x['group']: x for x in json.load(open(fp, encoding='utf-8'))}
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
CLASH = 'T209 第 2 条「撞车」：认成同一支以后有两场开球相差不到 48 小时；程序不自己认，交给人看'
KNOCK = 'T209 范围第 8 条「淘汰了又出现」：同一届里输掉淘汰赛以后又出场；程序不自己认，交给人看'
S2018 = 'https://www.svenskfotboll.se/matchfakta/'
R = {
    '中北美冠/1601': (CLASH, [44.0], '接口把那场中北美冠写晚了一天：真的是 2021-04-14 当地 18:00（周三），离 04-17 的美职揭幕战隔着将近三天，不是两支队。', [
        src('2021_Toronto_FC_season', '2021-04-14 18:00 EDT 中北美冠十六强第二回合 Toronto FC 2–1 León；2021-04-17 14:00 EDT 美职第一场 CF Montréal 4–2 Toronto FC', [1359, 733]),
        src('mls_tor_leon.html', '美职官网赛后稿：周三晚上 2-1 赢 León')]),
    '中北美冠/1603': (CLASH, [43.0], '接口把那场美职写早了一天：对达拉斯是 2023-03-11，football-data 那一行也是 03-11；离 03-08（当地）那场中北美冠隔着将近三天。', [
        src('2023_Vancouver_Whitecaps_FC_season', '2023-03-08 中北美冠主场；2023-03-11 美职主场对 FC Dallas', [831, 834])]),
    '中北美冠/9569': (CLASH, [46.0], '接口把那场美职写早了一天：对纽约红牛是 2024-02-25，football-data 那一行也是 02-25；离 02-22（当地）那场中北美冠隔着将近三天。', [
        src('2024_Nashville_SC_season', '2024-02-22 18:00 CST 中北美冠第一轮客场；2024-02-25 美职第一场对 New York Red Bulls', [824, 118])]),
    '英锦标赛/1359': (KNOCK, [], '2026-01-13 十六强 1–2 输给 Swindon Town 以后，英格兰足球联赛判 Swindon 违规用了两名不合资格的球员、取消资格，卢顿顶上去踢八强——人没换。', [
        src('2025–26_EFL_Trophy', '脚注：Luton Town were fully reinstated and awarded a walkover after Swindon Town were ordered to withdraw … for fielding two ineligible players；卢顿接着踢了八强、四强', [3651, 3779])]),
    '日天皇杯/288': (KNOCK, [], '2018-06-06 第二轮点球 4–5 输给奈良俱乐部，因为点球大战裁判用错规则，日本足协定了 06-28 重踢点球，名古屋 7–6 赢、进了第三轮——人没换。', [
        src('2018_Emperor\'s_Cup', '注 1：第二轮名古屋鲸–奈良俱乐部的点球大战重踢；第三轮 08-22 客场对 Sanfrecce Hiroshima', [1009])]),
    '日天皇杯/279': (CLASH, [42.0], '熊本地震那年：日乙第 12 轮对熊本从 05-07 改到 2016-08-25（周四）补踢，08-27（周六）就是天皇杯第一轮，真赛程就这么紧。', [
        src('jl5917.html', '日职官网：第 12 轮 札幌对熊本的补赛定在 8 月 25 日 19:00'),
        src('jl6781.html', '日职官网：8 月 25 日札幌 1-0 赢熊本'),
        src('sk485929.html', '2016-08-27 天皇杯第一轮札幌 3-0 赢筑波大学'),
        src('2016_Emperor\'s_Cup', '2016-08-27 第一轮 Hokkaido Consadole Sapporo 对筑波大学')]),
    '葡萄牙杯/4724': (KNOCK, [], '2018–19 这一届有复活赛：第一轮输掉的队里抽 22 支进第二轮，阿尔维卡是其中一支——人没换。', [
        src('2018–19_Taça_de_Portugal', '复活名单（第一轮输球的 22 支队进第二轮）里有 Alverca (CP)', [1231, 1234]),
        src('dn_repesca.html', '葡萄牙《每日新闻》2018-09-11：第二轮抽签和复活的球队名单')]),
    '葡萄牙杯/4716': (KNOCK, [], '2016–17 这一届有复活赛：第二轮＝第一轮的 60 支胜者加 15 支复活队，卡萨皮亚第一轮点球输给 Fabril Barreiro 以后复活——人没换。', [
        src('dn1617.html', '葡萄牙《每日新闻》全届成绩：第一轮 Casa Pia – (+) Fabril Barreiro 1-1（加时 2-2，点球 10-11）；第二轮 (+) Casa Pia – Pinhalnovense 2-1；第三轮又出场'),
        src('2016–17_Taça_de_Portugal', '第二轮：60 支第一轮胜者加 15 支复活队', [47])]),
    '瑞典杯/2171': (CLASH, [47.5, 47.0], '都是周一踢联赛、周三踢瑞典杯第二轮：2020 年 09-28 对卡尔马、09-30 对奥斯卡港；2021 年 08-16 对厄勒布鲁、08-18 对维特兰达。', [
        src('2020–21_Svenska_Cupen', '2020-09-30 第二轮 Oskarshamns AIK 0–0（点球 5–3）Varbergs BoIS；瑞典足协比赛页 ' + S2018 + 'oskarshamns-aik-varbergs-bois-fc-svenska-cupen-herrar/4710053/', [861]),
        src('2021–22_Svenska_Cupen', '2021-08-18 第二轮 Hvetlanda GIF 0–5 Varbergs BoIS', [810])]),
    '瑞典杯/2170': (CLASH, [42.0], '周五（2020-10-16）踢联赛、周日（10-18）踢瑞典杯第二轮，真赛程就这么紧。', [
        src('2020–21_Svenska_Cupen', '2020-10-18 第二轮 Ekedalens SK 0–2 GAIS；瑞典足协比赛页 ' + S2018 + 'ekedalens-sk-gais-svenska-cupen-herrar/4710041/', [1058])]),
    '瑞典杯/2240': (CLASH, [47.5], '周一（2020-09-28）踢联赛、周三（09-30）踢瑞典杯第二轮。', [
        src('2020–21_Svenska_Cupen', '2020-09-30 第二轮 Assyriska BK 0–5 Mjällby AIF；瑞典足协比赛页 ' + S2018 + 'assyriska-bk-mjallby-aif-svenska-cupen-herrar/4710052/', [845])]),
    '挪威杯/325': (CLASH, [36.0, 45.0], '头一对里的联赛（2021-07-31 对斯特罗姆）是取消的，没踢；后一对是周四（2026-08-20）欧协联附加赛、周六（08-22）挪威杯第一轮，真赛程就这么紧。', [
        src('2026–27_Norwegian_Football_Cup', '2026-08-22 16:00 第一轮 Ulfstind (4) 0–5 Tromsø (1)；挪威足协比赛页 https://www.fotball.no/fotballdata/kamp/?fiksId=9176796', [1002])]),
    '英联赛杯/74': (CLASH, [43.25], '周四（2011-08-11，电视直播）踢联赛杯第一轮、周六（08-13）踢英甲第二轮，真赛程就这么紧。', [
        src('2011–12_Sheffield_Wednesday_F.C._season', '2011-08-11 19:45 联赛杯 Sheffield Wednesday 0–0 Blackpool（点球 4–2）；2011-08-13 15:00 英甲 Bournemouth 2–0 Sheffield Wednesday', [1346, 675])]),
    '亚冠精英/2939': (CLASH, None, '2016 年那 16 场是两家的：10 场是阿联酋迪拜的 Al-Nasr（另登记排除，见排除清单草稿；库里收着的是 7 场，所以上面写的场数里有 7 场是错号的），剩下 6 场和以后各季都是沙特的利雅胜利；扣掉那 10 场以后没有隔不到 48 小时的。', [
        src('2016_AFC_Champions_League_group_stage', 'A 组是阿联酋 Al-Nasr，B 组是沙特 Al-Nassr', [186, 407]),
        src('2016_AFC_Champions_League_knockout_stage', '十六强、八强踢的是阿联酋 Al-Nasr', [312, 585])]),
}
out = {}
for key, (rule, hours, text, sources) in R.items():
    x = facts[key]; lg, pid = x['league'], x['pid']; canon = x['canonical']
    near = x['near']
    if hours is None: near = [p for p in near if not any(a['match_id'] in {'apif:254035', 'apif:254036', 'apif:254043', 'apif:254044', 'apif:254058', 'apif:254075', 'apif:254092', 'apif:254115', 'apif:254129', 'apif:254146'} for a in p['matches'])]; hours = []
    assert [p['hours'] for p in near] == hours, (key, [p['hours'] for p in near])
    rv = x['review']
    ev = dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=sha(fm),
              review_list=dict(path='state/audit/apif_identity_review.csv', sha256=sha(revp), section=rv['section'], reason=rv['reason'], count=rv['count']) if rv else None,
              project_team_id=str(x['proj']), provisional_team_row_id=str(x['prov']), matches_in_league=x['count'], first_kickoff=x['first'], last_kickoff=x['last'],
              bound_elsewhere=[dict(league=l, status=s, name=n, basis=t) for l, s, c, n, t in x['elsewhere']],
              note='同一个接口队号 %s 在别的赛事已有对照，是同一支正式球队（%s）；接口在本赛事给的英文名是 %s。' % (pid, canon, x['english']))
    if not rv: del ev['review_list']; ev['note'] += '别处的对照在这一批里一起请批，所以它还没进认队清单。'
    second = dict(kind='clash_reviewed' if rule == CLASH else 'knockout_reviewed', rule=rule, pairs=near, review=text, public_sources=sources)
    out.setdefault(lg, {})[pid] = dict(binding_scope={'category': 'club/men/senior/first', 'leagues': [lg]}, canonical=canon, evidence=[ev, second], name=x['english'], status='proposed')
body = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
open(outp, 'w', encoding='utf-8').write(body)
print('条目', sum(len(v) for v in out.values()), {l: list(v) for l, v in out.items()}); print('字节', len(body.encode()), 'sha256', hashlib.sha256(body.encode()).hexdigest())
