"""Check only two real T157-b weekly folds against the published c73a55ad bytes."""
import gc,hashlib,json,logging,os,resource,signal,subprocess,threading,time
from pathlib import Path
ROOT=Path('/tmp/t157-old-check');OUT=Path('/workspace/work/t164-t157-regression');CODE=Path('/dev/shm/t164-replay-conservative-23757e0d');DATABASE=ROOT/'candidate/feeds.db';START=time.perf_counter();OUT.mkdir(exist_ok=True)
(OUT/'runner.pid').write_text(str(os.getpid())+'\n')
finished=threading.Event();peak={'rss_bytes':0}
def monitor():
 while not finished.wait(.5):
  rss=next(int(line.split()[1])*1024 for line in Path('/proc/self/status').read_text().splitlines() if line.startswith('VmRSS:'));peak['rss_bytes']=max(peak['rss_bytes'],rss)
  if rss>int(2.4*1024**3):
   (OUT/'resource-pause.json').write_text(json.dumps({'pid':os.getpid(),'rss_bytes':rss,'reason':'Pause before exceeding requested extra RAM budget'})+'\n');print('PAUSED: RSS budget reached',flush=True);os.kill(os.getpid(),signal.SIGSTOP)
threading.Thread(target=monitor,daemon=True).start()
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import t157_replay as replay
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule,read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import ZONES_PATH,read_league_zones
from zucai.predict.goal_pricing.t157_model import Trial
logging.basicConfig(level=logging.INFO)
def sha(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source_hash():
 h=hashlib.sha256()
 for p in sorted((CODE/'src').rglob('*.py')):h.update(p.relative_to(CODE).as_posix().encode()+b'\0'+p.read_bytes()+b'\0')
 return h.hexdigest()
head=subprocess.check_output(['git','-C',str(CODE),'rev-parse','HEAD'],text=True).strip();assert head=='23757e0d47c41f171bd199df0ca8021e2a5f91c9';code_before=source_hash();db_before=sha(DATABASE);assert db_before=='4923b3e9ccff833d6edd1b5a39f54afd4e86cacbbc96caa12f326f3fa925d25a'
selection=Path('/workspace/work/t157-rerun/checkpoint/selection.json');assert sha(selection)=='867e9503ac019029ebee67b8334bed313dab1747e054f06e62d124bace094f33';frozen=json.loads(selection.read_bytes());trial=Trial(**frozen['selected']['t157-b']);published_manifest=json.loads((ROOT/'published/acceptance/2026-12-06-t157/manifest.json').read_bytes());assert sha(ZONES_PATH)==published_manifest['league_zones_sha256'];assert replay._snapshot_inputs(DATABASE)['archive_sha256']==published_manifest['archive_sha256']
print('Locked inputs and current23757e0d source verified; loading one corpus',flush=True)
corpus=load_corpus(DATABASE,with_absences=True);zones=read_league_zones();engine=replay._read_session(DATABASE)
with Session(engine) as session:schedule=MotivationSchedule(corpus._fixtures,zones,read_schedule_rounds(session))
engine.dispose();worker=replay.Replay(corpus,schedule,zones);_,_,boundary,end,_=replay._clock_limits(replay.SELECTION_START,replay.HOLDOUT_START,replay.HOLDOUT_START,'2026-12-01T00:00:00+08:00',fixture=False);folds=replay._folds(corpus.matches(boundary,end));decoder=json.JSONDecoder()
def span(text,keys,start=0):
 i=start
 while text[i].isspace():i+=1
 assert text[i]=='{';i+=1
 while True:
  while text[i].isspace():i+=1
  key,i=decoder.raw_decode(text,i)
  while text[i].isspace():i+=1
  assert text[i]==':';i+=1
  while text[i].isspace():i+=1
  begin=i;_,i=decoder.raw_decode(text,i)
  if key==keys[0]:return span(text,keys[1:],begin) if len(keys)>1 else text[begin:i].encode()+b'\n'
  while text[i].isspace():i+=1
  assert text[i]==',';i+=1
summary=[]
for index in (2,22):
 started=time.perf_counter();cutoff,batch=folds[index];old=json.loads((Path('/workspace/work/t157-rerun/checkpoint/holdout')/f'{index:03}.json').read_bytes());ids=[r['match_id'] for r in batch];assert cutoff.isoformat()==old['cutoff'] and len(batch)==old['size'];assert hashlib.sha256(replay._json(ids)).hexdigest()==old['ids'];lines=(ROOT/f'reference-fold-{index:03}.jsonl').read_bytes().splitlines(keepends=True);refs=[json.loads(line) for line in lines];assert [r['match_id'] for r in refs]==ids
 print(json.dumps({'fold':index,'cutoff':cutoff.isoformat(),'matches':len(batch),'stage':'prepare'}),flush=True)
 fold,baseline,targets=worker.prepare(cutoff,batch);predictions=fold.predict(trial,targets);mismatches=[];maximum=0.0;want=OUT/f'expected-{index:03}-t157-b.jsonl';got=OUT/f'computed-{index:03}-t157-b.jsonl'
 with want.open('wb') as left,got.open('wb') as right:
  for key,raw,reference,prediction in zip(ids,lines,refs,predictions,strict=True):
   expected=span(raw.decode(),('predictions','t157-b'));actual=replay._json(prediction);left.write(expected);right.write(actual)
   # Probability keys are mapped explicitly for the numeric diagnostic.
   max_delta=max(abs(prediction['probabilities'][pool][key2]-reference['predictions']['t157-b']['probabilities'][pool][key2]) for pool in prediction['probabilities'] for key2 in prediction['probabilities'][pool]);maximum=max(maximum,max_delta)
   if actual!=expected:mismatches.append({'match_id':key,'max_probability_delta':max_delta,'expected_sha256':hashlib.sha256(expected).hexdigest(),'actual_sha256':hashlib.sha256(actual).hexdigest()})
 result={'index':index,'cutoff':cutoff.isoformat(),'matches':len(batch),'ordered_match_ids_sha256':old['ids'],'expected_prediction_sha256':sha(want),'actual_prediction_sha256':sha(got),'full_prediction_bytes_identical':not mismatches,'mismatches':mismatches,'max_probability_delta':maximum,'seconds':time.perf_counter()-started};summary.append(result);(OUT/f'fold-{index:03}.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='mismatches'}),flush=True);del fold,baseline,targets,predictions,refs,lines;gc.collect()
finished.set();code_after=source_hash();db_after=sha(DATABASE);assert code_after==code_before and db_after==db_before
report={'schema_version':1,'checked_code_commit':head,'source_tree_sha256_before':code_before,'source_tree_sha256_after':code_after,'original_data_commit':'85d3c3ad1a26ddf66c762cc958401cdda21c7ed6','database':str(DATABASE),'database_sha256':db_after,'selection_sha256':sha(selection),'published_reference_commit':'c73a55ad','checked_model':'t157-b','trial':frozen['selected']['t157-b'],'folds':summary,'recomputed_matches':sum(r['matches'] for r in summary),'published_total_matches':6396,'all_6396_recomputed':False,'all_checked_prediction_bytes_identical':all(r['full_prediction_bytes_identical'] for r in summary),'used_after_cutoff':worker.used_after_cutoff+worker.baseline.used_after_cutoff,'rss_peak_bytes':max(peak['rss_bytes'],resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024),'elapsed_seconds':time.perf_counter()-START,'environment':{k:os.environ.get(k) for k in ('PYTHONHASHSEED','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','NUMEXPR_NUM_THREADS')}}
(OUT/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True)
