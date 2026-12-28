"""拿 #554 自己的 _approved 逐条过建队清单草稿（临时补上审批字段，只在内存里）。用法：PYTHONPATH=<#554 的 src> python -B chk_first.py <first_teams json…>"""
import json, sys
from zucai.identity_first_teams import _approved
from zucai.identity_categories import load_categories
from zucai.league_registry import load_registry
cats = load_categories(load_registry()); n = 0
for p in sys.argv[1:]:
    for row in json.load(open(p, encoding='utf-8'))['decisions']:
        r = dict(row, status='approved', approved_by='qw5563680', approved_utc='2026-12-27T00:00:00Z', approval_pr='https://github.com/qw5563680/FOOTBALL/pull/567', review_url='https://github.com/qw5563680/FOOTBALL/pull/567#issuecomment-1')
        try: k, name, lg = _approved(r, cats); n += 1
        except Exception as e: print('不过', row['provider_team_id'], row['canonical'], repr(e)[:200])
print('过', n)
