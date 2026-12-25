import pathlib, sys
p = pathlib.Path(sys.argv[1]); s = p.read_text(encoding="utf-8")
def sub(old, new):
    global s
    assert s.count(old) == 1, (old[:30], s.count(old)); s = s.replace(old, new)
sub("   - 和 T219 的「挡过的重新排队」放在一起，同样每次都做、不写「做过了」的标记；做第二遍改动 0 条。\n",
    "   - 「最后一张真回执」的定义（Claude 数数用的就是它）：这一场这一样的审计行里，`outcome=ingested` 且行键不是 `capture:` 开头的，加上整份被拒的（`outcome=rejected` 且 `reason` 不是「解析拒绝」），取采集时刻最晚的一张；时刻一样取审计里靠后的。它的 `detail` 里 `rejected` 大于 0，就是「有行被挡」。\n"
    "   - 和 T219 的「挡过的重新排队」放在一起，同样每次都做、不写「做过了」的标记；做第二遍改动 0 条。\n"
    "   - 只动历史补采的记录（`history`），赛前首发的记录不动。重问以后还有行被挡的，照现在的规矩记成出错（`stats_batch.py` 第 683–686 行），不会再被这一条排进来。\n")
p.write_text(s, encoding="utf-8"); print("ok", len(s))
