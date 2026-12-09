# chain_jl.py : unattended run of the 胶原 seated swap film. Each GPU step waits for the shared GPU lock (gpu_slot) by itself.
# source mask -> plates -> shot plan -> shot masks (+fix) -> swap -> lip sync -> tone -> background -> join, inserts, build B. Log: chain_jl.log
import subprocess,sys,os,time; from pathlib import Path
H=Path(__file__).parent; PY=str(Path(sys.executable).with_name('python.exe')); env={**os.environ,'PFX':'jl','CAPS':'A,B,C'}
LOG=open(H/'chain_jl.log','a',encoding='utf8',buffering=1)
if (H/'chain_jl.started').exists(): print(time.strftime('%H:%M:%S'),'already started once, skip',file=LOG); sys.exit(0)
(H/'chain_jl.started').write_text(time.strftime('%Y-%m-%d %H:%M:%S'))
def step(*a):
    print(time.strftime('%H:%M:%S'),'START',*a,file=LOG); r=subprocess.run([PY,'-X','utf8',*a],cwd=H,env=env,stdout=LOG,stderr=subprocess.STDOUT,creationflags=0x08000000)   # no console window per step
    print(time.strftime('%H:%M:%S'),'END',a[0],r.returncode,file=LOG); return r.returncode
DONE=sys.argv[1:]   # step names already done, e.g. srcmask.py plates.py prep.py
for s in (['srcmask.py'],['plates.py'],['prep.py'],['ipmask.py','A','B','C'],['fixmask.py','A','B','C'],['ipmask.py','A','B','C','--post'],
          ['ipswap.py','A','B','C'],['iplip.py','A','B','C'],['iptone.py'],['ipbg.py','A','B','C'],['ipfinal.py','join'],['ipfinal.py','ins'],['ipfinal.py','build','B']):
    if s[0] in DONE: continue
    if step(*s): print('CHAIN_JL STOPPED',file=LOG); sys.exit(1)
print('CHAIN_JL DONE',file=LOG)
