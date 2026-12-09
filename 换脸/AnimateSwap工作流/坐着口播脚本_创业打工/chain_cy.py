# chain_cy.py : GPU chain for the 创业打工 seated video on production ComfyUI 8189 (each step takes the shared GPU lock itself)
import subprocess,sys,os,time; from pathlib import Path
H=Path(__file__).parent; PY=sys.executable; env={**os.environ,'PFX':'cy','CAPS':'A,B,C'}
LOG=open(H/'chain_cy.log','a',encoding='utf8',buffering=1)
def step(*a):
    print(time.strftime('%H:%M:%S'),'START',*a,file=LOG); r=subprocess.run([PY,'-X','utf8',*a],cwd=H,env=env,stdout=LOG,stderr=subprocess.STDOUT)
    print(time.strftime('%H:%M:%S'),'END',a[0],r.returncode,file=LOG); return r.returncode
for s in (['ipmask.py','A','B','C'],['ipswap.py','A','B','C'],['iplip.py','A','B','C'],['iptone.py'],['ipbg.py','A','B','C']):
    if step(*s): print('CHAIN STOPPED',file=LOG); sys.exit(1)
print('CHAIN DONE',file=LOG)
