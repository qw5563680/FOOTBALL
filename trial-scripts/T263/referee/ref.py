"""裁判名字补得出多少：把数据分支里全部赛程赛季页原件读一遍，每场留最新一页的裁判那一栏。只读，断网。
用法：python3 -I ref.py <backfill 文件夹> <仓库> <数据提交号> <out.jsonl>
每行＝[比赛编号, 赛事编号, 赛事名, 国家, 赛季, 轮次, 开球, 状态, 裁判]"""
import glob, json, os, subprocess, sys
folder, repo, commit, outp = sys.argv[1:5]
want = {}
for p in sorted(glob.glob(os.path.join(folder, '*.json'))):
    run = os.path.basename(p)[:-5]
    for s in json.load(open(p, encoding='utf-8')).get('scopes', []):
        raw = s.get('raw') or {}
        if raw.get('path') and '/fixtures_' in raw['path']:
            want['state/catalogue/%s/backfill/%s' % (run, raw['path'])] = raw.get('fetched_at_utc') or ''
proc = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
best = {}; bad = 0; lost = 0
for path, when in sorted(want.items(), key=lambda x: x[1]):
    proc.stdin.write(('%s:%s\n' % (commit, path)).encode()); proc.stdin.flush()
    head = proc.stdout.readline().decode().split()
    if head[-1] == 'missing': bad += 1; continue
    data = proc.stdout.read(int(head[2])); proc.stdout.read(1)
    for r in json.loads(data).get('response') or []:
        f = r['fixture']; name = (f.get('referee') or '').strip()
        old = best.get(f['id'])
        if old and old[8] and not name: lost += 1; name = old[8]          # 新的一页把名字弄没了：留旧的
        best[f['id']] = [f['id'], r['league']['id'], r['league']['name'], r['league'].get('country'), r['league']['season'], r['league']['round'], f['date'][:19], f['status']['short'], name]
proc.stdin.close()
with open(outp, 'w', encoding='utf-8') as g:
    for k in sorted(best): g.write(json.dumps(best[k], ensure_ascii=False) + '\n')
print('原件', len(want), '缺', bad, '场', len(best), '新页把名字弄没的', lost)
