# 照主干现在的日期表，模型读伤停时 2027 年 2 月的欧冠、欧罗巴比赛认不认得赛季。用法：ucl_feb.py <程序根>
import sys
sys.path.insert(0, sys.argv[1] + "/src")
from zucai.features import injuries as F
pages = F.InjuryPages([], [])
for league, days in (("欧冠", ("2027-01-20", "2027-01-27", "2027-01-28", "2027-02-16", "2027-03-09", "2027-05-29")),
                     ("欧罗巴", ("2027-01-28", "2027-01-29", "2027-02-18", "2027-05-19")),
                     ("俄超", ("2026-12-06", "2027-03-01", "2027-05-29", "2027-05-30"))):
    print(league, {d: pages._strict_scope(dict(league=league, kickoff_utc=d + "T20:00:00Z"), catalogue_scope=True) for d in days})
