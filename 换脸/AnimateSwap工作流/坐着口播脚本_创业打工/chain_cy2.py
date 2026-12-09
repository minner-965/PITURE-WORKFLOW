# chain_cy2.py : after the first chain's B/C swap (pid in argv) finishes: redo A (mask patched by fixmask.py), then lip sync, tone, background
import subprocess,sys,os,time; from pathlib import Path
H=Path(__file__).parent; PY=sys.executable; env={**os.environ,'PFX':'cy','CAPS':'A,B,C'}
LOG=open(H/'chain_cy.log','a',encoding='utf8',buffering=1)
def alive(pid): return str(pid) in subprocess.run(['tasklist','/FI',f'PID eq {pid}','/NH'],capture_output=True,text=True).stdout
def step(*a):
    print(time.strftime('%H:%M:%S'),'START',*a,file=LOG); r=subprocess.run([PY,'-X','utf8',*a],cwd=H,env=env,stdout=LOG,stderr=subprocess.STDOUT)
    print(time.strftime('%H:%M:%S'),'END',a[0],r.returncode,file=LOG); return r.returncode
if len(sys.argv)>1:
    print(time.strftime('%H:%M:%S'),'chain2 waiting for pid',sys.argv[1],file=LOG)
    while alive(sys.argv[1]): time.sleep(15)
for s in (['ipswap.py','A'],['iplip.py','A','B','C'],['iptone.py'],['ipbg.py','A','B','C']):
    if step(*s): print('CHAIN2 STOPPED',file=LOG); sys.exit(1)
print('CHAIN2 DONE',file=LOG)
