"""比赛编号 → 存档原件的路径和哈希（认队清单里记的哈希，对到各批目录 backfill.json 里写的路径）。只读。
用法：python3 -I origin.py <数据文件夹> <backfill.json 文件夹> <apif 比赛编号…>；当模块用：origins(数据文件夹, backfill 文件夹, 编号集合) → {编号: [dict(path, sha256, fetched, league_id, season, league)]}"""
import csv, glob, json, os, sys
csv.field_size_limit(10 ** 8)


def paths(folder):
    out = {}
    for p in sorted(glob.glob(os.path.join(folder, '*.json'))):
        run = os.path.basename(p)[:-5]
        for s in json.load(open(p, encoding='utf-8')).get('scopes', []):
            raw = s.get('raw') or {}
            if raw.get('path'):
                out.setdefault(raw.get('sha256'), dict(path='state/catalogue/%s/backfill/%s' % (run, raw['path']), sha256=raw.get('sha256'), fetched=raw.get('fetched_at_utc'), code=str(s.get('code')), season=s.get('season')))
    return out


def origins(data, folder, ids):
    where, out = paths(folder), {i: [] for i in ids}
    for r in csv.DictReader(open(os.path.join(data, 'apif_identity_matches.csv'), encoding='utf-8', newline='')):
        k = 'apif:' + r['provider_match_id'].replace('apif:', '')
        if k in out:
            w = where.get(r['raw_sha256'])
            out[k].append(dict(league_id=r['league_id'], season=r['season'], league=r['league'], kickoff=r['kickoff_utc'], home=r['home'], away=r['away'], sha256=r['raw_sha256'], path=w and w['path'], fetched=w and w['fetched']))
    return out


if __name__ == '__main__':
    got = origins(sys.argv[1], sys.argv[2], {x if x.startswith('apif:') else 'apif:' + x for x in sys.argv[3:]})
    for k, v in got.items():
        print(k, len(v), '份')
        for x in v:
            print('   ', x['league'], x['season'], x['kickoff'][:16], x['home'], '-', x['away'], '|', x['sha256'][:16], x['path'], x['fetched'])
