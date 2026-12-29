import subprocess, sys
from pathlib import Path
X, runner = Path(sys.argv[1]), sys.argv[2]
M = "src/zucai/cloud_odds_probe.py"; W = ".github/workflows/football-feeds.yml"; F = "src/zucai/cloud_feeds.py"
muts = [
 (M, "MAX_REQUESTS = 15", "MAX_REQUESTS = 16"),
 (M, "BEHIND = 1, (1, 3, 6, 8, 15)", "BEHIND = 1, (1, 3, 6, 9, 15)"),
 (M, 'r"\\basian handicap\\b"', 'r"handicap"'),
 (M, "bet = min(handicaps", "bet = max(handicaps"),
 (M, 'if offer["id"] == bet', 'if offer["id"] or bet'),
 (M, 'for key in ("value", "handicap")', 'for key in ("value",)'),
 (M, "if labels}", "if labels or name}"),
 (M, "_publish(archive, root, meta, before, [QUOTA])", "_publish(archive, root, meta, before, [QUOTA, REPORT])"),
 (M, "except (KeyError, TypeError, AttributeError) as exc:", "except KeyError as exc:"),
 (M, "remaining_after=RESERVE", "remaining_after=0"),
 (M, 'if document.get("errors") not in ([], {}):', 'if document.get("errors") is None:'),
 (M, "if self.stopped or self.client", "if self.client"),
 (M, "kinds_known=kinds is not None", "kinds_known=True"),
 (M, 'os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"', 'False'),
 (M, 'or os.environ.get("ZUCAI_OPERATION") != "probe"', ''),
 (M, 'or os.environ.get("GITHUB_REF") != "refs/heads/main"', ''),
 (M, "for page in range(2, ahead + 1):", "for page in range(2, ahead):"),
 (M, "page=pages)[0] if pages > 1 else None", "page=2)[0] if pages > 1 else None"),
 (M, "item[\"read\"] += 1", "item[\"read\"] = 1"),
 (M, "item.update(http=meta", "dict(http=meta"),
 (F, '''            if args.probe_kind == "odds":
                parser.error("odds probe 只问固定的几天，无需指定范围")
''', ""),
 (W, 'in {"fixture-batch", "odds"} and (', 'in {"fixture-batch"} and ('),
 (W, "args=(--probe-kind odds)", "args=(--probe-kind people)"),
 (W, " || fromJSON(inputs.options || '{}').probe_kind == 'odds'", ""),
]
missed = 0
for n, (name, a, b) in enumerate(muts, 1):
    p = X / name; old = p.read_text(encoding="utf-8")
    assert old.count(a) == 1, (n, old.count(a), a)
    p.write_text(old.replace(a, b), encoding="utf-8")
    try:
        r = subprocess.run(["bash", runner, str(X), "tests/test_t266_odds_probe.py"], capture_output=True, text=True)
    finally:
        p.write_text(old, encoding="utf-8")
    bad = "failed" in r.stdout or "error" in r.stdout.lower()
    missed += not bad
    if not bad: print(n, "没抓到", a[:70])
print("改坏", len(muts), "处，没抓到", missed)
