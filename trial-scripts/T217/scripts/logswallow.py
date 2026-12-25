# 只试 Python 标准库：闹钟的异常要是正好在写日志时抛出来，会不会被 logging 吞掉。
import io, logging, signal, sys, time

class Deadline(Exception):
    pass

class DeadlineBase(BaseException):
    pass

def run(kind):
    def stop(*_):
        raise kind
    class Slow(io.StringIO):
        def write(self, s):
            time.sleep(0.3)          # 闹钟 0.1 秒后响，正好落在写日志里
            return super().write(s)
    log = logging.getLogger("t" + kind.__name__)
    log.propagate = False
    handler = logging.StreamHandler(Slow())
    log.addHandler(handler)
    previous = signal.signal(signal.SIGALRM, stop)
    err = sys.stderr
    sys.stderr = io.StringIO()
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.1)
        log.warning("x")
        return "被吞掉了，程序接着往下走"
    except BaseException as exc:
        return "抛出来了：" + type(exc).__name__
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        sys.stderr = err

print(sys.version.split()[0], "Exception 子类：", run(Deadline))
print(sys.version.split()[0], "BaseException 子类：", run(DeadlineBase))
