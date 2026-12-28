"""T237-3 第 3 条：国家队少年队、女足在别的赛事里又记了一份的 45 组，批准条目草稿。事实取 facts45.json（现数的）。只写文件。
类别照实写这支队在本赛事里的类别：亚洲杯23＝U23、奥运男足＝U23 奥运、女足三项＝女足成年；「国际友谊赛」登记的是成年男足，这 13 支去踢的是 U23，所以写 U23（和荷乙那 4 支预备队一样的写法：赛事是一线队的，条目写预备队）。
用法：python3 -I mk45.py <facts45.json> <feed_manifest.json> <数据提交号> <out.json>"""
import hashlib, importlib.util, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); src = m.source
fp, fm, commit, outp = sys.argv[1:5]
facts = json.load(open(fp, encoding='utf-8')); manifest = hashlib.sha256(open(fm, 'rb').read()).hexdigest()
CAT = {'亚洲杯23': 'national/men/U23/standard', '国际友谊赛': 'national/men/U23/standard', '奥运男足': 'national/men/U23/olympic', '女亚洲杯': 'national/women/senior/standard', '女东亚锦': 'national/women/senior/standard', '奥运女足': 'national/women/senior/standard'}
CLASH = 'T209 第 2 条「撞车」：认成同一支以后有两场开球相差不到 48 小时；程序不自己认，交给人看'
OUT = {'国际友谊赛/10177': {'apif:1642997', 'apif:1643012'}}  # 另登记排除：那两场是韩国另一支队（U21）踢的
ZH = '真赛程就这么紧：'
NEAR = {
    '国际友谊赛/10937': ([46.25], ZH + '2023 年西亚 U23 锦标赛（伊拉克），06-14、06-16 小组赛，06-18 半决赛，06-20 决赛，隔两天一场，都是同一支伊朗 U23。', [src('2023_WAFF_U-23_Championship', '06-16 Palestine 1–1 Iran；06-18 半决赛 Iran 0–0 Jordan（点球 4–3）；06-20 决赛 Iran 1–1 Iraq', [296, 419, 455])]),
    '国际友谊赛/10960': ([44.0], ZH + '2026 年 11 月波来古（越南嘉莱）四队邀请赛，11-10、11-12、11-14 各一场。', [src('vnp_1148335.html', '越通社：越南、泰国、卡塔尔、新加坡四支 U23 单循环')]),
    '女东亚锦/17896': ([42.0], ZH + '2025 东亚杯女足第一轮预赛（中国珠海），2023-11-30、12-02、12-04、12-06 四天踢完。', [src('2025_EAFF_E-1_Football_Championship_(women)', '第一轮预赛：11-30 香港 0–11 朝鲜，12-02 北马里亚纳 1–6 香港', [118, 119, 120, 141, 142, 143])] if len(sys.argv) > 5 else []),
    '女东亚锦/21343': ([42.0], ZH + '同上，2025 东亚杯女足第一轮预赛。', [src('2025_EAFF_E-1_Football_Championship_(women)', '第一轮预赛：12-02 朝鲜 19–0 蒙古，12-04 北马里亚纳 0–17 朝鲜', [160, 161, 162, 185, 186, 187])] if len(sys.argv) > 5 else []),
}
out = {}; seen = set()
for x in facts:
    lg, pid, key = x['league'], x['pid'], x['group']; gone = OUT.get(key, set())
    near = [p for p in x['near'] if not any(a['match_id'] in gone for a in p['matches'])]
    want, text, pages = NEAR.get(key, ([], '', [])); assert [p['hours'] for p in near] == want, (key, [p['hours'] for p in near]); seen.add(key)
    ev = dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=manifest, project_team_id=str(x['proj']), provisional_team_row_id=str(x['prov']),
              matches_in_league=x['count'], first_kickoff=x['first'], last_kickoff=x['last'], bound_elsewhere=[dict(league=l, status=s, name=n, basis=t) for l, s, c, n, t in x['elsewhere']],
              note='同一个接口队号 %s 在「%s」已有对照（同一批请批），是同一支队（%s）；接口在两边给的英文名都是 %s。' % (pid, x['elsewhere'][0][0], x['canonical'], x['english']))
    assert len({n for *_, n, t in x['elsewhere']} | {x['english']}) == 1, (key, x['elsewhere'], x['english'])
    if gone: ev['note'] += '其中 %s 另登记排除（那两场是韩国的 U21 踢的），批的是剩下的 %d 场。' % ('、'.join(sorted(gone)), x['count'] - len(gone))
    evs = [ev]
    if near: evs.append(dict(kind='clash_reviewed', rule=CLASH, pairs=near, review=text, public_sources=pages))
    out.setdefault(lg, {})[pid] = dict(binding_scope={'category': CAT[lg], 'leagues': [lg]}, canonical=x['canonical'], evidence=evs, name=x['english'], status='proposed')
assert not set(NEAR) - seen
body = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
open(outp, 'w', encoding='utf-8').write(body)
print('条目', sum(len(v) for v in out.values()), {l: len(v) for l, v in out.items()}); print('字节', len(body.encode()), 'sha256', hashlib.sha256(body.encode()).hexdigest())
