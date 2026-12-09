# runs after the SCAIL-2 full frames: masks -> clean edges -> lip sync -> mouth paste (driver only) -> final whole-head pass
P=/d/AnimateSwap/ComfyUI/python_embeded/python.exe; I=/d/AnimateSwap/ComfyUI/ComfyUI/input; O=/d/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap
until sed -n '/=== RUN15 ===/,$p' swapseg.log | grep -q "SCAIL2R DONE"; do sleep 5; done
cp $O/SCAIL_F2_d5_704_dk_00003.mp4 $I/xf_F2.mp4; cp $O/SCAIL_G9_d5_704_dk_00002.mp4 $I/xf_G9.mp4
$P -X utf8 samA.py xF2=xf_F2.mp4 xG9=xf_G9.mp4
$P -X utf8 ssfull.py F2=F2=SCAIL_F2_d5_704_dk_00003.mp4 F3=F3=SCAIL_F3_d5_704_dk_00001.mp4 G1=G9=SCAIL_G9_d5_704_dk_00002.mp4 G2=G2=SCAIL_G2_d5_704_dk_00001.mp4 G3=G3=SCAIL_G3_d5_704_dk_00001.mp4 || exit 1
$P -X utf8 lip4.py prep F2 F3 G1 G2 G3 || exit 1
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8189 -State Listen | % { Stop-Process -Id \$_.OwningProcess -Force }"; sleep 8
$P -X utf8 lip4.py run G2 G1 F2 F3 G3
$P -X utf8 lip4.py paste G2:low G1:low F2:low F3:low G3:low || exit 1
$P -X utf8 fhead.py prep G2 G1 F2 F3 G3 F1 G4 || exit 1
$P -X utf8 fhead.py run G2 G1 F2 F3 G3 F1 G4
$P -X utf8 fhead.py paste G2 G1 F2 F3 G3 F1 G4 && echo CHAIN OK
