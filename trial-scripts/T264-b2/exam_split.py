"""大考的考题照程序的问法数（两段的起止用程序自己的常数）。用法：exam_split.py <仓库> <数据提交> <截点> <mini.py 所在目录>（内存小库，断网）"""
import collections, sys
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, sys.argv[4])
from mini import build
from zucai.predict.goal_pricing.history import HistoryCorpus, _full_training_rows
from zucai.predict.goal_pricing.t164_selection import HOLDOUT_START, SELECTION_START
engine = build(sys.argv[1], sys.argv[2])
with Session(engine) as session: corpus = HistoryCorpus(session)
print("两段起止", SELECTION_START, HOLDOUT_START)
ends = [pd.Timestamp(e) for e in sys.argv[3].split(",")]
for name, start, end in (("挑参数", SELECTION_START, HOLDOUT_START), *(("留出", HOLDOUT_START, e) for e in ends)):
    rows = corpus.matches(start, end); kept = _full_training_rows([dict(r) for r in rows])
    print(name, "到", end, len(rows), "→", len(kept), "第一场", str(rows[0]["kickoff_utc"])[:16], "最后", str(rows[-1]["kickoff_utc"])[:16], collections.Counter(r["source"] for r in rows).most_common())
whole = corpus.matches(SELECTION_START, ends[-1]); early = {r["match_id"] for r in corpus.matches(SELECTION_START, HOLDOUT_START)}
late = [r for r in whole if r["kickoff_utc"] < HOLDOUT_START and r["match_id"] not in early]
print("两段都没有的（踢的时候在前一段，比分是后来才采到的）", len(late), collections.Counter(r["league"] for r in late).most_common(8), "从", str(min(r["kickoff_utc"] for r in late))[:10], "到", str(max(r["kickoff_utc"] for r in late))[:10])
