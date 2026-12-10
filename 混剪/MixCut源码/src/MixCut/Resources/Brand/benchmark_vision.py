"""Optional local frame captions; models are supplied separately from MixCut."""
from runtime_paths import path as runtime_path
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request
from contextlib import ExitStack
from gpu_slot import gpu_slot, others_waiting
from local_llama import runtime_server, start_server

from store import BIN, DATA, ROOT


# The local vision model. Source, revision, license and checksums: vision/SOURCE.txt.
VISION_MODEL = 'Qwen3VL-2B-Instruct'


def paths():
    home = Path(os.environ.get('MIXCUT_CONTENT_LOCAL_MODEL_DIR', ROOT / 'WechatVideo/work/revision-tools/local-editor'))
    vision = home / 'vision'
    name = os.environ.get('MIXCUT_VISION_MODEL') or VISION_MODEL  # override only for side-by-side tests
    return (home / 'runtime/llama-server.exe', vision / (name + '-Q4_K_M.gguf'),
            vision / ('mmproj-' + name + '-Q8_0.gguf'))


def available():
    server, weights, projector = paths()
    return (server.is_file() or runtime_server().is_file()) and weights.is_file() and projector.is_file() and (runtime_path('ffmpeg')).is_file()


class Vision:
    def __init__(self, opener, progress=None, *, force_backend=None, cpu_when_busy=False, parallel=1):
        # parallel: request slots of one server, for a batch whose worker threads share this model.
        self.opener = opener
        self.parallel = max(1, int(parallel))
        self.on_gpu = False
        self.progress = progress or (lambda message: None)
        self.proc = None
        self.force_backend = force_backend
        self.cpu_when_busy = cpu_when_busy
        self.gpu = ExitStack()

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None
        self.gpu.close()

    def start(self):
        self.close()
        backend = self.force_backend
        if backend is None and self.cpu_when_busy and others_waiting():
            backend = 'CPU'  # another job is queued for the GPU: do not take it back from under it
            self.progress('其他任务在等显卡，使用 CPU 核对当前画面')
        if backend != 'CPU':
            try:
                self.gpu.enter_context(gpu_slot("MixCut 画面核查", on_wait=self.progress,
                    wait_seconds=0 if self.cpu_when_busy else None))
            except TimeoutError:
                if not self.cpu_when_busy or backend is not None:
                    raise
                backend = 'CPU'
                self.progress('显卡正在运行其他任务，使用 CPU 核对当前画面')
        server, weights, projector = paths()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}'
        DATA.mkdir(parents=True, exist_ok=True)
        start_server(self, server, ['-m', weights, '--mmproj', projector,
            '--host', '127.0.0.1', '--port', port, '-c', 4096 * self.parallel, '-np', self.parallel,
            '-t', min(12, os.cpu_count() or 4)], DATA / 'local-vision.log', self.opener, self.progress,
            force_backend=backend)
        self.on_gpu = backend != 'CPU'

    def caption_shots(self, ref, shots):
        if not available():
            return []
        if self.proc is None or self.proc.poll() is not None:
            self.progress('正在启动本机视觉模型')
            self.start()
        captions = []
        for number, shot in enumerate(shots, 1):
            self.progress(f'正在分析画面：第 {number} 镜 / 共 {len(shots)} 镜')
            frame = subprocess.check_output([str(runtime_path('ffmpeg')), '-nostdin', '-v', 'error',
                '-ss', str(shot['frame_time']), '-i', str(ref['path']), '-frames:v', '1',
                '-vf', 'scale={0}:{0}:force_original_aspect_ratio=decrease'.format(int(ref.get('scale') or 384)), '-f', 'image2pipe',
                '-c:v', 'mjpeg', '-'], stderr=subprocess.PIPE, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if not frame:
                raise ValueError('无法读取镜头关键帧')
            url = 'data:image/jpeg;base64,' + base64.b64encode(frame).decode('ascii')
            payload = {'messages': [{'role': 'user', 'content': [
                {'type': 'image_url', 'image_url': {'url': url}},
                {'type': 'text', 'text': ref.get('question') or '用一句简体中文概括画面中能直接看到的人、机器和场景，不要猜测具体动作、产品、工序和用途；不要读取或提及任何文字。'}]}],
                'temperature': 0.1, 'max_tokens': int(ref.get('max_tokens') or 100)}
            request = urllib.request.Request(self.url + '/v1/chat/completions',
                data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
            with self.opener.open(request, timeout=180) as response:
                caption = json.load(response)['choices'][0]['message']['content'].strip()
            if not caption:
                raise ValueError('视觉模型未返回画面描述')
            captions.append(caption)
        return captions
