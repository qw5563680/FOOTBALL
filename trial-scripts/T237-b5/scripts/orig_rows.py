"""把一批接口比赛的存档原件从数据分支取出来、对过哈希，抽出那几场的原样字段（场地、比分、加时、点球、轮次）。只读。
用法：python3 -I orig_rows.py <数据文件夹> <backfill 文件夹> <仓库> <数据提交号> <out.json> <比赛编号…>"""
import hashlib, importlib.util, json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('origin', os.path.join(here, 'origin.py')); origin = importlib.util.module_from_spec(spec); spec.loader.exec_module(origin)
data, folder, repo, commit, outp = sys.argv[1:6]
ids = {x if x.startswith('apif:') else 'apif:' + x for x in sys.argv[6:]}
got = origin.origins(data, folder, ids); files, out = {}, {}
for k in sorted(ids, key=lambda x: int(x[5:])):
    v = [x for x in got[k] if x['path']]
    if not v: print('没有原件', k); continue
    x = max(v, key=lambda x: x['fetched'] or '')
    if x['path'] not in files:
        raw = subprocess.run(['git', '-C', repo, 'show', commit + ':' + x['path']], check=True, capture_output=True).stdout
        assert hashlib.sha256(raw).hexdigest() == x['sha256'], x['path']
        files[x['path']] = {r['fixture']['id']: r for r in json.loads(raw)['response']}
    r = files[x['path']][int(k[5:])]; f, s = r['fixture'], r['score']
    out[k] = dict(match_id=k, raw_path=x['path'], raw_sha256=x['sha256'], request=dict(league=x['league_id'], season=x['season']), kickoff_utc=f['date'][:19] + 'Z' if f['date'].endswith('+00:00') else f['date'],
                  competition=r['league']['name'], round=r['league']['round'], status=f['status']['short'], home='%s %s' % (r['teams']['home']['id'], r['teams']['home']['name']), away='%s %s' % (r['teams']['away']['id'], r['teams']['away']['name']),
                  goals=[r['goals']['home'], r['goals']['away']], fulltime=[s['fulltime']['home'], s['fulltime']['away']], extratime=[s['extratime']['home'], s['extratime']['away']], penalty=[s['penalty']['home'], s['penalty']['away']],
                  venue=', '.join(x for x in ((f.get('venue') or {}).get('name'), (f.get('venue') or {}).get('city')) if x) or None)
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for k, r in out.items(): print(k, r['competition'], r['round'], r['kickoff_utc'][:16], r['status'], r['home'], r['goals'], r['away'], '｜加时', r['extratime'], '点球', r['penalty'], '｜', r['venue'])
