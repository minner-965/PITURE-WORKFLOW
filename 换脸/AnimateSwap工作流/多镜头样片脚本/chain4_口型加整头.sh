P=/d/AnimateSwap/ComfyUI/python_embeded/python.exe; I=/d/AnimateSwap/ComfyUI/ComfyUI/input; O=/d/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap
$P -X utf8 ssfull.py F1=F1=SCAIL_F1_c2_704_one_00001.mp4 G4=G4=SCAIL_G4_c2_704_00001.mp4 G1=G9=SCAIL_G9_d5_704_mix_00001.mp4 || exit 1
$P -X utf8 lip4.py prep F1 G4 G1 || exit 1
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8189 -State Listen | % { Stop-Process -Id \$_.OwningProcess -Force }"; sleep 8
$P -X utf8 lip4.py run F1 G4 G1
$P -X utf8 lip4.py paste F1:low G4:low G1:low || exit 1
$P -X utf8 fhead.py prep F1 G4 G1 || exit 1
$P -X utf8 fhead.py run F1 G4 G1
A=""; for t in G1 G4 F1; do f=$(ls $O/SCAIL_${t}_fh_512_0000?.mp4 | tail -1); cp $f $I/ho_$t.mp4; A="$A hd$t=fh_$t.mp4 ho$t=ho_$t.mp4"; done
$P -X utf8 samA.py $A; $P -X utf8 fhead.py paste F1 G4 G1 && $P -X utf8 faces.py 27 F1 G4 G1 && echo CHAIN4 OK
