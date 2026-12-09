# go.sh script args... : detached launch
W=$(cygpath -w "$PWD/$1"); shift; A=""; for x in "$@"; do A="$A,'$x'"; done
powershell.exe -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'D:\AnimateSwap\ComfyUI\python_embeded\python.exe' -ArgumentList '-X','utf8','\"$W\"'$A"
