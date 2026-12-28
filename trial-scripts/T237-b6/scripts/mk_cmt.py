"""把队名大单（total_v3.md）和往期写法清单拼成贴在 #228 的那一条；开头三段沿用上一次贴的，另加一段改动说明。
用法：python3 -I mk_cmt.py <total_v3.md> <3_sfc_history_list.md> <上一次贴的.md> <改动说明.md> <out.md>"""
import sys
a, b, old, note, out = sys.argv[1:]; R = lambda p: open(p, encoding='utf-8').read(); t = R(a).rstrip('\n'); h = R(b).rstrip('\n').split('\n'); n = h[0].rsplit('要登记的', 1)[1].strip()
assert h[0].startswith('# 往期开奖记录里认不出的队名'); body = '\n'.join(('#' + l if l.startswith('## ') else l) for l in h[1:]).strip('\n')
i = t.index('| 哪一类 | 多少 |'); o = R(old); k = o.index('| 哪一类 | 多少 |'); head = o[:k].split('\n'); j = next(x for x, l in enumerate(head) if l.startswith('数据提交')); head[j:j] = R(note).rstrip('\n').split('\n') + ['']
t = '\n'.join(head) + t[i:] + '\n\n## 附：第七类里的 %s，往期开奖记录里认不出的写法（2004 年起，T242-2）\n\n' % n + body + '\n'
open(out, 'w', encoding='utf-8').write(t); print('字', len(t), '字节', len(t.encode()))
