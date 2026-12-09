"""Conservative local autoscaler; cooperative retirement never interrupts a film."""
import ctypes,json,msvcrt,os,shutil,subprocess,time,sys
from pathlib import Path
from cli_anything.wechat_public.production_cli import slots,read_target,write_target

BATCH=Path(__file__).resolve().parents[5]
LOG=BATCH/'production-feed'/'autoscale.jsonl'
CLI=Path(sys.executable).parent/'cli-anything-wechat-public.exe'

def times():
    class T(ctypes.Structure):_fields_=[('lo',ctypes.c_ulong),('hi',ctypes.c_ulong)]
    i,k,u=T(),T(),T()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i),ctypes.byref(k),ctypes.byref(u)):raise OSError('GetSystemTimes failed')
    def v(x):return (x.hi<<32)+x.lo
    return v(i),v(k),v(u)

def process_counters():
    # Native OS process inventory; no command lines or window access.
    command="$p=Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId; $c=Get-Process | Select-Object Id,CPU; @{tree=@($p);cpu=@($c)} | ConvertTo-Json -Compress -Depth 4"
    raw=subprocess.check_output(['powershell.exe','-NoProfile','-Command',command],timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    d=json.loads(raw.decode('utf-8-sig'));parents={int(x['ProcessId']):int(x['ParentProcessId']) for x in d['tree']}
    cpu={int(x['Id']):float(x['CPU'] or 0) for x in d['cpu']}
    return parents,cpu

def latest_slot_events(path,current_slots):
    """Read the complete append-only log; a damaged line affects only itself."""
    starts={s['pid']:s.get('started') for s in current_slots if s.get('active') and s.get('pid')}
    latest={}
    try:
        with path.open('r',encoding='utf8',errors='replace') as f:
            for line in f:
                try:event=json.loads(line)
                except (ValueError,TypeError):continue
                if not isinstance(event,dict):continue
                pid=event.get('pid');start=starts.get(pid);at=event.get('at')
                if pid not in starts or not isinstance(at,str) or (start and at<start):continue
                latest[pid]=event
    except OSError:pass
    return list(latest.values())

def slot_activity(current_slots,events,previous_cpu,previous_working):
    parents,cpu=process_counters();activity=[];active_now=set()
    for slot in current_slots:
        if not slot['active']:continue
        root=slot['pid'];children={root}
        while True:
            more={pid for pid,parent in parents.items() if parent in children}-children
            if not more:break
            children.update(more)
        # A newly observed process has no interval baseline; its lifetime CPU
        # must not be mistaken for work performed during this sample.
        delta=sum(max(0,cpu.get(pid,0)-previous_cpu.get(pid,cpu.get(pid,0))) for pid in children)
        own=[e for e in events if e.get('pid')==root];last=own[-1] if own else {}
        phase=last.get('phase',last.get('event','unknown'))
        if delta>=.5 and phase in ('prepare_materials','voice_wait_or_record','local_pipeline','visual_render','local_qa'):active_now.add(root)
        activity.append({'slot':slot['slot'],'pid':root,'phase':phase,'article_id':last.get('id'),'cpu_seconds_delta':round(delta,2),'working':root in active_now})
    sustained=len(active_now & previous_working)
    return cpu,active_now,activity,sustained

def scale_decision(samples,guardian_count,working_sustained,backlog,requested=8):
    if len(samples)<5:return 'hold'
    if (requested>=8 and guardian_count>=requested and guardian_count<16 and working_sustained>=max(7,requested-1) and backlog>=10 and
        all(x['cpu']<55 and x['gpu'] is not None and x['gpu']<60 and x['memory_gib']>7 and x['disk_gib']>8 for x in samples[-5:])):
        return 'grow'
    if guardian_count>requested and all(x['cpu']>95 or x['memory_gib']<3 or x['disk_gib']<5 for x in samples[-5:]):return 'retire'
    return 'hold'

def metrics(previous,previous_cpu,previous_working):
    from cli_anything.wechat_public.production_cli import slots
    current=times();di=current[0]-previous[0];dt=current[1]-previous[1]+current[2]-previous[2]
    cpu=round(100*(1-di/dt),1) if dt>0 else 100
    class M(ctypes.Structure):_fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),('available',ctypes.c_ulonglong),('total_page',ctypes.c_ulonglong),('avail_page',ctypes.c_ulonglong),('total_virtual',ctypes.c_ulonglong),('avail_virtual',ctypes.c_ulonglong),('avail_extended',ctypes.c_ulonglong)]
    m=M();m.length=ctypes.sizeof(m);ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    gpu=None
    try:
        out=subprocess.check_output(['nvidia-smi','--query-gpu=utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
        gpu=int(out.splitlines()[0].strip())
    except (OSError,ValueError,subprocess.SubprocessError):pass
    current_slots=slots(BATCH);live=[s for s in current_slots if s['guardian_active']]
    events=latest_slot_events(BATCH/'production-feed/worker-log.jsonl',current_slots)
    try:cpu_map,now_working,activity,working=slot_activity(current_slots,events,previous_cpu,previous_working)
    except (OSError,ValueError,subprocess.SubprocessError):cpu_map,now_working,activity,working=previous_cpu,set(),[],0
    try:
        data=json.loads((BATCH/'production-feed/sources.json').read_text(encoding='utf8'))
        pending=sum(1 for x in data['articles'] if x.get('production',{}).get('state')=='not_started')
    except (OSError,ValueError,KeyError):pending=0
    return current,cpu_map,now_working,{'activity':activity,'cpu':cpu,'memory_gib':round(m.available/1024**3,2),'disk_gib':round(shutil.disk_usage(BATCH).free/1024**3,2),'gpu':gpu,'guardians':len(live),'borrowed':sum(1 for x in current_slots if x['borrowed'] and not x['guardian_active']),'working_nonwaiting':working,'backlog':pending}

def main():
    d=BATCH/'production-feed';d.mkdir(parents=True,exist_ok=True)
    with (d/'autoscaler.lock').open('a+b') as lock:
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        (d/'autoscaler.pid').write_text(str(os.getpid()),encoding='ascii')
        previous=times();previous_cpu={};previous_working=set();samples=[]
        while True:
            time.sleep(30)
            try:previous,previous_cpu,previous_working,m=metrics(previous,previous_cpu,previous_working)
            except Exception:continue
            samples=(samples+[m])[-5:]
            control=read_target(BATCH);requested=int(control.get('requested',0));target=int(control.get('target',0))
            action='hold';decision=scale_decision(samples,m['guardians'],m['working_nonwaiting'],m['backlog'],requested)
            if target>0 and m['guardians']+m['borrowed']<target and m['memory_gib']>=3 and m['disk_gib']>=5:
                subprocess.run([str(CLI),'--json','production','start','--jobs',str(target),'--adaptive'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
                action=f'restore_target_{target}';samples=[];decision='hold'
            if requested==0:decision='hold'
            if decision=='grow':
                target=m['guardians']+1
                subprocess.run([str(CLI),'--json','production','start','--jobs',str(target),'--adaptive'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
                action=f'grow_to_{target}';samples=[]
            elif decision=='retire':
                live=[x for x in slots(BATCH) if x['guardian_active'] and x['slot']>requested]
                if live:
                    n=max(x['slot'] for x in live);write_target(BATCH,requested,max(requested,n-1));(d/'slots'/f'{n}.retire').write_text('retire after current job',encoding='utf8');action=f'retire_{n}';samples=[]
            (d/'activity.tmp').write_text(json.dumps({'sampled_at':time.time(),**m},ensure_ascii=False),encoding='utf8');os.replace(d/'activity.tmp',d/'activity.json')
            with LOG.open('a',encoding='utf8') as f:f.write(json.dumps({'at':time.time(),**m,'action':action},ensure_ascii=False)+'\n')
if __name__=='__main__':main()
