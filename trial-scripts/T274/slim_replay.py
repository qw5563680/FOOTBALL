"""把 12-06 那次回放的逐场产物瘦成只剩现在每天用的 t148-v1（别的模型一眼不看），别的字段照原样，给 exam_extras 用。
git show <提交>:<predictions.jsonl.zst> | python -I slim_replay.py <出口 predictions.jsonl>"""
import io,json,sys
import zstandard
n=0
with zstandard.ZstdDecompressor().stream_reader(sys.stdin.buffer) as s, open(sys.argv[1],'w',encoding='utf-8',newline='\n') as out:
    for line in io.TextIOWrapper(s,encoding='utf8'):
        r=json.loads(line); x=r['predictions'].get('t148-v1')
        keep={k:r[k] for k in ('match_id','kickoff_utc','cutoff_utc','actual','league')}
        keep['predictions']={'t148-v1':None if not x else {'probabilities':None if not x.get('probabilities') else {'had':x['probabilities']['had']}}}
        out.write(json.dumps(keep,ensure_ascii=False)+'\n'); n+=1
print(n,'场')
