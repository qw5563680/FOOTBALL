"""把数据分支里全部赛程赛季页原件读一遍，每场只留：编号、赛事、赛季、轮次、开球、主客编号和名字、场地、城市、状态、比分。只读，一次 git cat-file --batch。
用法：python3 -I venues.py <backfill 文件夹> <仓库> <数据提交号> <out.jsonl>"""
import glob, json, os, subprocess, sys
folder, repo, commit, outp = sys.argv[1:5]
want = {}
for p in sorted(glob.glob(os.path.join(folder, '*.json'))):
    run = os.path.basename(p)[:-5]
    for s in json.load(open(p, encoding='utf-8')).get('scopes', []):
        raw = s.get('raw') or {}
        if raw.get('path') and '/fixtures_' in raw['path']: want['state/catalogue/%s/backfill/%s' % (run, raw['path'])] = raw.get('fetched_at_utc') or ''
print('原件', len(want), flush=True)
proc = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
best = {}; bad = 0
for i, (path, when) in enumerate(sorted(want.items(), key=lambda x: x[1])):
    proc.stdin.write(('%s:%s\n' % (commit, path)).encode()); proc.stdin.flush()
    head = proc.stdout.readline().decode().split()
    if head[-1] == 'missing': bad += 1; continue
    data = proc.stdout.read(int(head[2])); proc.stdout.read(1)
    for r in json.loads(data).get('response') or []:
        f = r['fixture']; v = f.get('venue') or {}
        best[f['id']] = (f['id'], r['league']['id'], r['league']['season'], r['league']['round'], f['date'][:19], r['teams']['home']['id'], r['teams']['home']['name'], r['teams']['away']['id'], r['teams']['away']['name'], v.get('name'), v.get('city'), f['status']['short'], r['goals']['home'], r['goals']['away'])
    if i % 200 == 0: print(i, len(best), flush=True)
proc.stdin.close()
with open(outp, 'w', encoding='utf-8') as g:
    for k in sorted(best): g.write(json.dumps(best[k], ensure_ascii=False) + '\n')
print('场', len(best), '缺原件', bad)
