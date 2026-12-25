# 只用于试改排查：程序把异常吞掉只记一句警告时，把当时的调用栈写到文件。
import logging, os, sys, traceback
_orig = logging.Logger.warning
def _warning(self, msg, *args, **kw):
    if sys.exc_info()[0] is not None:
        with open(os.environ["TBPLUG_OUT"], "a", encoding="utf-8") as f:
            f.write("==== %s\n%s\n" % (msg, traceback.format_exc()))
    return _orig(self, msg, *args, **kw)
logging.Logger.warning = _warning
