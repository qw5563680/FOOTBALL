"""从单子里拆出附一、附二，照主干拼出树。用法：prove.py <单子.md> <仓库> <基底>"""
import re,sys,hashlib,subprocess,tempfile,os
from pathlib import Path
t=Path(sys.argv[1]).read_text(encoding="utf-8"); repo=sys.argv[2]; base=sys.argv[3]
blocks=[m.group(3) for m in re.finditer(r"^(`{4})(\w*)\n(.*?)^\1$",t,re.S|re.M)]; assert len(blocks)==2,len(blocks)
for b in blocks:
    s=hashlib.sha256(b.encode()).hexdigest(); assert t.count(s)==1; print("SHA-256 对",s[:16],b.count("\n"),"行")
with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
    env=dict(os.environ,GIT_INDEX_FILE=d+"/i"); g=lambda *a,i=None: subprocess.run(["git","-C",repo,*a],env=env,input=i,capture_output=True,check=True).stdout.decode().strip()
    g("read-tree",base); g("apply","--cached","-",i=blocks[0].encode()); b=g("hash-object","-w","--stdin",i=blocks[1].encode()); g("update-index","--add","--cacheinfo",f"100644,{b},tests/test_t263_referees.py"); tree=g("write-tree")
    print("树",tree,"单子里写着" if tree in t else "单子里没写这个树！")
