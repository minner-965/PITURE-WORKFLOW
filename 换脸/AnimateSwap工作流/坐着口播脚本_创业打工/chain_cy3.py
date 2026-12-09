# chain_cy3.py : resume after the 12-08 pause: lip sync C, tone, background, then join, inserts, build B
import subprocess,sys,os,time; from pathlib import Path
H=Path(__file__).parent; PY=sys.executable; env={**os.environ,'PFX':'cy','CAPS':'A,B,C'}
LOG=open(H/'chain_cy.log','a',encoding='utf8',buffering=1)
if (H/'chain3.started').exists(): print(time.strftime('%H:%M:%S'),'chain3 already started once, skip',file=LOG); sys.exit(0)
(H/'chain3.started').write_text(time.strftime('%Y-%m-%d %H:%M:%S'))
def alive(pid): return str(pid) in subprocess.run(['tasklist','/FI',f'PID eq {pid}','/NH'],capture_output=True,text=True).stdout
def step(*a):
    print(time.strftime('%H:%M:%S'),'START',*a,file=LOG); r=subprocess.run([PY,'-X','utf8',*a],cwd=H,env=env,stdout=LOG,stderr=subprocess.STDOUT)
    print(time.strftime('%H:%M:%S'),'END',a[0],r.returncode,file=LOG); return r.returncode
if len(sys.argv)>1:
    print(time.strftime('%H:%M:%S'),'chain3 waiting for pid',sys.argv[1],file=LOG)
    while alive(sys.argv[1]): time.sleep(15)
for s in (['iplip.py','C'],['iptone.py'],['ipbg.py','A','B','C'],['ipfinal.py','join'],['ipfinal.py','ins'],['ipfinal.py','build','B']):
    if step(*s): print('CHAIN3 STOPPED',file=LOG); sys.exit(1)
print('CHAIN3 DONE',file=LOG)
