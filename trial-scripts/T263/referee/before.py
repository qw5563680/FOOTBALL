"""赛前拿不拿得到裁判名字：季页原件每一页有采集时间，看采集那一刻还没开球的比赛，离开球多久、裁判那一栏有没有字。只读。
用法：python3 -I before.py <backfill 文件夹> <仓库> <数据提交号>"""
import collections, datetime as dt, glob, json, os, subprocess, sys
folder, repo, commit = sys.argv[1:4]; want = {}
for p in sorted(glob.glob(os.path.join(folder, '*.json'))):
    run = os.path.basename(p)[:-5]
    for s in json.load(open(p, encoding='utf-8')).get('scopes', []):
        raw = s.get('raw') or {}
        if raw.get('path') and '/fixtures_' in raw['path']: want['state/catalogue/%s/backfill/%s' % (run, raw['path'])] = raw.get('fetched_at_utc') or ''
proc = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).replace(tzinfo=None)
B = [(6, '6 小时内'), (24, '6–24 小时'), (48, '1–2 天'), (72, '2–3 天'), (168, '3–7 天')]
n = collections.defaultdict(lambda: [0, 0]); lg = collections.defaultdict(lambda: [0, 0]); seen = set()
for path, when in sorted(want.items(), key=lambda x: x[1]):
    proc.stdin.write(('%s:%s\n' % (commit, path)).encode()); proc.stdin.flush(); head = proc.stdout.readline().decode().split()
    data = proc.stdout.read(int(head[2])); proc.stdout.read(1)
    if not when: continue
    at = T(when)
    for r in json.loads(data).get('response') or []:
        f = r['fixture']
        if f['status']['short'] not in ('NS', 'TBD'): continue
        h = (T(f['date']) - at).total_seconds() / 3600
        for top, label in B:
            if 0 < h <= top:
                if (f['id'], label) in seen: break
                seen.add((f['id'], label)); n[label][0] += 1; n[label][1] += bool(f.get('referee'))
                if top <= 24: lg[r['league']['name']][0] += 1; lg[r['league']['name']][1] += bool(f.get('referee'))
                break
print('采集时间', min(filter(None, want.values()))[:16], max(want.values())[:16])
for top, label in B: print(label, '有 %d/%d' % (n[label][1], n[label][0]))
print('一天以内，按赛事：', '；'.join('%s %d/%d' % (k, b, a) for k, (a, b) in sorted(lg.items(), key=lambda x: -x[1][0])[:25]))
