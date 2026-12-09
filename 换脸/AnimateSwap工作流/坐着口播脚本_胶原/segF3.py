import sys; sys.path.insert(0,'.')
import numpy as np; from clean2 import load,save,I,O
C=[(0,42),(42,84),(84,125)]
if sys.argv[1]=='cut':
    for k in('fh','ho'):
        v=load(I/f'{k}_F3.mp4'); print(len(v))
        for n,(a,b) in zip('abc',C): save(I/f'{k}_F3{n}.mp4',np.stack(list(v[a:b])),4)
else:
    for k in('hd','ho'):
        m=np.concatenate([load(sorted(O.glob(f'maskA_{k}F3{n}_0000?.mp4'))[-1]) for n in 'abc']); print(k,len(m),[int((x[...,0]>127).mean()*100) for x in m]); save(O/f'maskA_{k}F3_00009.mp4',m,4)
