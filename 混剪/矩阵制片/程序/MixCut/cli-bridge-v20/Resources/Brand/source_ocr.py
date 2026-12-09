"""Bounded local frame OCR; results are candidates, never transcripts."""
from runtime_paths import path as runtime_path
import asyncio
import importlib.util
import math
import os
import json
import sys
from pathlib import Path
import subprocess
import tempfile
from store import BIN, DATA, ROOT


def workspace_root():
    for root in [ROOT, *BIN.parents, *DATA.parents]:
        if (root / 'WechatVideo/work/account-series/2025-2026/ocr_public.py').is_file():
            return root
    return ROOT


def candidates(ref):
    root = workspace_root()
    helper = root / 'WechatVideo/work/account-series/2025-2026/ocr_public.py'
    ffmpeg = runtime_path('ffmpeg')
    python = root / 'WechatVideo/_kit/runtime/python/python.exe'
    if sys.version_info[:2] != (3, 12):
        if not python.is_file():
            raise ValueError('本机OCR运行环境不可用，请人工查看原片')
        try:
            result = subprocess.run([str(python),str(Path(__file__).resolve()),'--worker'], input=json.dumps(ref,ensure_ascii=False), encoding='utf8', capture_output=True, timeout=180, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0), env={**os.environ,'PYTHONUTF8':'1'})
        except subprocess.TimeoutExpired as exc:
            raise ValueError('本机OCR超时，请稍后重试或人工查看原片') from exc
        if result.returncode:
            raise ValueError('本机OCR运行失败：' + result.stderr[-500:])
        return json.loads(result.stdout)
    if not helper.is_file() or not ffmpeg.is_file():
        raise ValueError('本机帧OCR组件或视频工具不可用，请人工查看原片')
    spec = importlib.util.spec_from_file_location('mixcut_existing_winrt_ocr', helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = module.OcrEngine.try_create_from_language(module.Language('zh-Hans-CN'))
    if engine is None:
        raise ValueError('本机中文OCR不可用，请人工查看原片')
    duration = float(ref.get('duration') or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('原片时长不可用')
    points = [round(duration * i / 12, 3) for i in range(12)]
    async def scan():
        rows=[]
        with tempfile.TemporaryDirectory(prefix='mixcut-ocr-') as tmp:
            for n, second in enumerate(points):
                image=Path(tmp)/f'frame-{n}.png'
                proc=subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-ss',str(second),'-i',str(ref['path']),'-frames:v','1','-vf','scale=trunc(iw*min(1\\,1600/iw)/2)*2:-2',str(image)],capture_output=True,timeout=45,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if proc.returncode or not image.exists():
                    rows.append({'seconds':second,'text':[],'error':'抽帧失败'});continue
                rows.append({'seconds':second,'text':await module.recognize(engine,image)})
        return rows
    return asyncio.run(scan())


def frame_boxes(paths):
    """Return WinRT OCR line boxes in image coordinates for each image."""
    root = workspace_root()
    python = root / 'WechatVideo/_kit/runtime/python/python.exe'
    if sys.version_info[:2] != (3, 12):
        if not python.is_file(): raise ValueError('本机 OCR 运行环境不可用')
        proc = subprocess.run([str(python), '-X', 'utf8', str(Path(__file__).resolve()), '--boxes-worker'],
                              input=json.dumps([str(p) for p in paths],ensure_ascii=False), encoding='utf8',
                              capture_output=True, timeout=180, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode: raise ValueError('本机 OCR 失败：'+proc.stderr[-600:])
        return json.loads(proc.stdout)
    helper = root / 'WechatVideo/work/account-series/2025-2026/ocr_public.py'
    spec = importlib.util.spec_from_file_location('mixcut_winrt_ocr_boxes', helper)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    engine = module.OcrEngine.try_create_from_language(module.Language('zh-Hans-CN'))
    if engine is None: raise ValueError('本机中文 OCR 不可用')
    async def scan():
        results=[]
        for path in paths:
            file=await module.StorageFile.get_file_from_path_async(str(Path(path).resolve()))
            stream=await file.open_async(module.FileAccessMode.READ)
            try:
                decoder=await module.BitmapDecoder.create_async(stream)
                bitmap=await decoder.get_software_bitmap_async()
                try:
                    result=await engine.recognize_async(bitmap); lines=[]
                    for line in result.lines:
                        words=list(line.words)
                        if not words: continue
                        boxes=[word.bounding_rect for word in words]
                        x=min(b.x for b in boxes);y=min(b.y for b in boxes)
                        right=max(b.x+b.width for b in boxes);bottom=max(b.y+b.height for b in boxes)
                        lines.append({'text':line.text,'box':[round(x,2),round(y,2),round(right-x,2),round(bottom-y,2)]})
                    angle=result.text_angle
                    results.append({'width':bitmap.pixel_width,'height':bitmap.pixel_height,'lines':lines,
                                    'text_angle':float(angle) if angle is not None else None})
                finally: bitmap.close()
            finally: stream.close()
        return results
    return asyncio.run(scan())

if __name__ == '__main__':
    if '--worker' in sys.argv:
        print(json.dumps(candidates(json.load(sys.stdin)),ensure_ascii=False))
    elif '--boxes-worker' in sys.argv:
        print(json.dumps(frame_boxes(json.load(sys.stdin)),ensure_ascii=False))
