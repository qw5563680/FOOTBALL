"""从单子里原样取出附一到附四、对哈希、装到干净的树上。用法：python3 -I from_ticket4.py <单子> <干净的树（主干＋#563）>"""
import hashlib, os, re, subprocess, sys
t = open(sys.argv[1], encoding='utf-8').read(); tree = sys.argv[2]
d = [x + '\n' for x in re.findall(r'\n```diff\n(.*?)\n```\n', t, re.S)]; p = [x + '\n' for x in re.findall(r'\n```python\n(.*?)\n```\n', t, re.S)]
assert (len(d), len(p)) == (2, 2), (len(d), len(p))
for x in (*d, *p): s = hashlib.sha256(x.encode()).hexdigest(); print(s[:16], s in t, len(x.splitlines()), '行'); assert s in t
for x in d: print('git apply', subprocess.run(['git', 'apply', '-'], input=x, text=True, cwd=tree).returncode)
for name, x in zip(('test_t261_provider_mistakes.py', 'test_t261_swapped_pages.py'), p): open(os.path.join(tree, 'tests', name), 'w', encoding='utf-8').write(x)
