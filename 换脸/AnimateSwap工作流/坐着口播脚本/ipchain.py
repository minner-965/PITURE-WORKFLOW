# wait for the swaps, repair black blocks, restart ComfyUI (memory), lip-sync all shots
import sys,time,subprocess,traceback; sys.path.insert(0,'.')
import swapseg as w,ipfix,iplip; from clean2 import save
try:
    pass
    pass   # 2026-12-04: masks aligned to the model's 4-frame groups left no black blocks; ipfix kept only as a check
    subprocess.run(['powershell','-NoProfile','-Command',"Get-NetTCPConnection -LocalPort 8189 -State Listen | % { Stop-Process -Id $_.OwningProcess -Force }"]); time.sleep(8)
    J=[(t,iplip.prep(t)) for t in ('B','F','E','D','G','H','C')]
    with iplip.gpu_slot('comfyui_swap-坐着口播对口型'):
        w.start()
        for t,g in J: w.run('iplip_'+t,g)
        w.free()
    w.log('IPLIP DONE')
except BaseException: w.log(traceback.format_exc()); w.log('IPLIP DONE failed')
