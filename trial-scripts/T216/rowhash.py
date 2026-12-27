"""Read-only: fingerprint of every training row the models read, and of the fixture identities."""
import hashlib, sys
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
corpus = history.load_corpus(Path(sys.argv[1]), with_absences=False)
rows = corpus._known_results(utc(sys.argv[2]))
h = hashlib.sha256()
for r in rows: h.update(repr(sorted(r.items(), key=lambda kv: kv[0])).encode())
print(len(rows), h.hexdigest()[:20], sorted(rows[0]))
f = hashlib.sha256()
for k in sorted(corpus._fixtures): f.update(repr(corpus.fixture(k)).encode())
print(len(corpus._fixtures), f.hexdigest()[:20], list(corpus._results.columns)[-6:])
