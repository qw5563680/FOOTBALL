"""把探路那一班的 889 页原件摊成一行一场（只读压缩包，不落地原件）。每行：[编号, 赛事号, 国家, 赛事名, 季, 轮次, 开球, 主队号, 主队, 客队号, 客队, 球场, 城市, 状态, 主进球, 客进球]
用法：python3 -I rawrows.py <a.zip> <out.jsonl>"""
import json, sys, zipfile
z = zipfile.ZipFile(sys.argv[1]); n = 0
with open(sys.argv[2], 'w', encoding='utf-8') as w:
    for i in z.namelist():
        if i.endswith('.meta.json'): continue
        for x in json.loads(z.read(i))['response']:
            f, l, t, g = x['fixture'], x['league'], x['teams'], x['goals']; v = f.get('venue') or {}
            w.write(json.dumps([f['id'], l['id'], l['country'], l['name'], l['season'], l.get('round'), f['date'], t['home']['id'], t['home']['name'], t['away']['id'], t['away']['name'], v.get('name'), v.get('city'), f['status']['short'], g['home'], g['away']], ensure_ascii=False) + '\n'); n += 1
print(n)
