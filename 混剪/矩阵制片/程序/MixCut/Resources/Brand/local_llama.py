"""Select and verify the runtime backend for local vision servers."""
import os
import re
import subprocess
import time
import json
from pathlib import Path
from store import BIN
from runtime_root import runtime_root


def runtime_server():
    return runtime_root() / 'runtime/llama-b6900-vulkan/llama-server.exe'


def start_server(owner, cpu_server, args, log_path, opener, progress, *, force_backend=None):
    """Prove GPU offload from the actual server log, otherwise retry CPU."""
    gpu = runtime_server()
    fallback_flags = ['--n-gpu-layers', '0'] + (['--no-mmproj-offload'] if '--mmproj' in args else [])
    candidates = [(gpu, 'Vulkan', ['--device', 'Vulkan0', '--n-gpu-layers', '99']),
                  (Path(cpu_server), 'CPU', fallback_flags)]
    if force_backend == 'Vulkan':
        candidates = candidates[:1]
    elif force_backend == 'CPU':
        cpu_flags = ['--device', 'none', '--n-gpu-layers', '0']
        if '--mmproj' in args:
            cpu_flags.append('--no-mmproj-offload')
        candidates = [(gpu if gpu.is_file() else Path(cpu_server), 'CPU', cpu_flags)]
    elif force_backend is not None:
        raise ValueError('未知模型后端')
    failures = []
    for server, backend, flags in candidates:
        if not server.is_file():
            failures.append(f'{backend} 运行库不存在：{server}')
            continue
        log_path.parent.mkdir(parents=True, exist_ok=True)
        offset = log_path.stat().st_size if log_path.exists() else 0
        try:
            progress(f'正在启动本机模型：{backend}')
            with log_path.open('ab') as log:
                log.write(('\n[MixCut] 尝试 %s，前次失败：%s\n' % (backend, '；'.join(failures) or '无')).encode('utf8'))
                log.flush()
                owner.proc = subprocess.Popen([str(server), *map(str,args), *flags], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=log,
                    env=dict(os.environ, PATH=str(server.parent)+os.pathsep+str(BIN)+os.pathsep+os.environ.get('PATH','')),
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for _ in range(180):
                if owner.proc.poll() is not None:
                    raise RuntimeError(f'进程退出码 {owner.proc.returncode}')
                try:
                    with opener.open(owner.url + '/health', timeout=1) as response:
                        if json.load(response).get('status') == 'ok': break
                except (OSError, ValueError): pass
                time.sleep(.5)
            else: raise RuntimeError('启动超时')
            if backend == 'Vulkan':
                with log_path.open('rb') as f:
                    f.seek(offset); details=f.read().decode('utf8','replace')
                if not re.search(r'offloaded\s+[1-9]\d*/\d+\s+layers?\s+to\s+GPU',details,re.I):
                    raise RuntimeError('启动日志没有实际 GPU 层卸载证据')
            owner.backend = backend
            progress('本机模型后端：' + backend + (('；GPU 回退原因：'+'；'.join(failures)) if failures else ''))
            with log_path.open('ab') as log:
                log.write(('[MixCut] 实际后端：'+backend+'；此前失败：'+('；'.join(failures) or '无')+'\n').encode('utf8'))
            return
        except (OSError, RuntimeError) as exc:
            try:
                with log_path.open('rb') as f:
                    f.seek(offset); tail=f.read()[-2000:].decode('utf8','replace').strip()
            except OSError: tail=''
            failures.append(f'{backend}: {exc}' + (f'；日志末尾：{tail}' if tail else ''))
            if owner.proc and owner.proc.poll() is None:
                owner.proc.terminate()
                try: owner.proc.wait(timeout=20)
                except subprocess.TimeoutExpired: owner.proc.kill(); owner.proc.wait()
            owner.proc = None
    raise RuntimeError('本机模型不可用：' + '；'.join(failures))
