"""从单子里原样取出附一、附二。用法：python3 -I from_ticket.py <单子> <树>"""
import hashlib, re, sys
t = open(sys.argv[1], encoding='utf-8').read(); tree = sys.argv[2]
d = re.search(r'\n```diff\n(.*?)\n```\n', t, re.S).group(1) + '\n'; p = re.search(r'\n```python\n(.*?)\n```\n', t, re.S).group(1) + '\n'
for x in (d, p): s = hashlib.sha256(x.encode()).hexdigest(); print(s, s in t)
open(tree + '/../from_ticket.diff', 'w', encoding='utf-8').write(d); open(tree + '/tests/test_t261_provider_mistakes.py', 'w', encoding='utf-8').write(p)
