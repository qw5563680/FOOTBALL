# 看那一条测试里的真正报错位置：把 1633 行的日志换成带堆栈的
import sys, logging
import pytest
import zucai.stats_batch as b
old = b.LOGGER.warning if hasattr(b, "LOGGER") else None
