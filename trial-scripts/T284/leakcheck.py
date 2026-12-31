import os
import pytest
WATCH = ("ZUCAI_DB",)
@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_protocol(item, nextitem):
    before = {k: os.environ.get(k) for k in WATCH}
    cwd = os.getcwd()
    yield
    for k in WATCH:
        now = os.environ.get(k)
        if now != before[k]:
            with open(os.environ["LEAK_OUT"], "a") as f:
                f.write(f"{item.nodeid}\t{k}\t{before[k]}\t{now}\n")
            if before[k] is None: os.environ.pop(k, None)
            else: os.environ[k] = before[k]
