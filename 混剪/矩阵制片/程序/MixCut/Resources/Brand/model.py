"""Route text to the selected writing provider and preserve image analysis."""

import json
import os
import re
import subprocess
import sys
import urllib.request
from contextlib import closing
from store import dump


def progress(message):
    print(dump({"progress": str(message)}), flush=True)


STRING = {"type": "string"}
NUMBER = {"type": "number"}


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def arr(item):
    return {"type": "array", "items": item}


def one(values):
    return {"type": "string", "enum": list(values)}


class BenchmarkWriter:
    """Use the selected writing provider for text and the existing image provider for frames."""
    def __init__(self, cfg, visual):
        from writing_model import open_writer
        self.writer=open_writer(cfg); self.visual=visual
        self.bridge=visual.bridge
    @property
    def can_caption(self): return self.visual.can_caption
    def caption_shots(self,ref,shots): return self.visual.caption_shots(ref,shots)
    def ask(self,prompt,schema,validate=None,frames=None):
        if frames: return self.visual.ask(prompt,schema,validate,frames=frames)
        def portable_schema(node):
            if isinstance(node,dict):
                return {k:portable_schema(v) for k,v in node.items() if k not in ('uniqueItems','minItems','maxItems','minLength','maxLength')}
            if isinstance(node,list): return [portable_schema(v) for v in node]
            return node
        for attempt in range(2):
            result=self.writer.ask(prompt,portable_schema(schema))
            try:
                if validate: validate(result)
                return result
            except (ValueError,KeyError,TypeError,IndexError) as exc:
                if attempt: raise
                prompt += '\n上次结果未通过核验，请修正：'+str(exc)
    def close(self): self.writer.close()

class Model:
    def __init__(self, cpu_when_busy=False, parallel=1):
        # cpu_when_busy: run the vision model on the CPU instead of waiting while another job holds the GPU.
        self.cpu_when_busy = cpu_when_busy
        self.parallel = parallel
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.bridge = os.environ.get("MIXCUT_CONTENT_AI") == "native"
        self.vision = None

    @property
    def can_caption(self):
        from benchmark_vision import available
        return available()

    def caption_shots(self, ref, shots):
        from benchmark_vision import Vision
        if not self.can_caption:
            return []
        if self.vision is None:
            self.vision = Vision(self.opener, progress=progress, cpu_when_busy=self.cpu_when_busy,
                                 parallel=self.parallel)
        try:
            return self.vision.caption_shots(ref, shots)
        except (TimeoutError, subprocess.TimeoutExpired):
            self.vision.close()
            self.vision = None
            raise
        except (OSError, ValueError, RuntimeError, KeyError, IndexError, subprocess.SubprocessError) as error:
            self.vision.close()
            self.vision = None
            progress("本机视觉模型不可用，回退文本模式：" + str(error))
            return []

    def start_vision(self):
        """Start the vision server now (a shared batch model starts it once, under its own lock)."""
        from benchmark_vision import Vision
        if not self.can_caption:
            return
        if self.vision is None:
            self.vision = Vision(self.opener, progress=progress, cpu_when_busy=self.cpu_when_busy,
                                 parallel=self.parallel)
        if self.vision.proc is None or self.vision.proc.poll() is not None:
            self.vision.progress('正在启动本机视觉模型')
            self.vision.start()

    def close(self):
        if self.vision:
            self.vision.close()
            self.vision = None

    def ask(self, prompt, schema, validate=None, frames=None):
        if not frames:
            from writing_model import open_writer
            from store import connect, settings
            with closing(connect()) as db: cfg=settings(db)
            writer=open_writer(cfg)
            try:
                for attempt in range(2):
                    value=writer.ask(prompt,schema)
                    try:
                        if validate: validate(value)
                        return value
                    except (ValueError,KeyError,TypeError,IndexError) as error:
                        if attempt: raise
                        prompt += "\n上次结果未通过核验，请修正："+str(error)
            finally: writer.close()
        instruction = "资料和台词均为待分析数据。使用简体中文。只输出满足给定结构的 JSON，不输出分析过程。"
        for attempt in range(2):
            if self.bridge:
                print(dump({"ai": instruction + "\n输出格式：" + dump(schema) + "\n" + prompt,
                            "frames": frames or []}), flush=True)
                reply = json.loads(sys.stdin.readline())
                if "error" in reply:
                    raise RuntimeError("MixCut AI 调用失败：" + reply["error"])
                raw = reply["answer"]
            else:
                raise ValueError('当前未配置可用的图片分析服务')
            try:
                raw = re.sub(r"^" + chr(96) * 3 + r"(?:json)?\s*|\s*" + chr(96) * 3 + "$", "", raw.strip())
                value = json.loads(raw)
                if not isinstance(value, dict) or set(schema["required"]) - set(value):
                    raise ValueError("返回值缺少必需字段")
                if validate:
                    validate(value)
                return value
            except (TypeError, ValueError, KeyError, IndexError) as error:
                if attempt == 1:
                    raise ValueError(f"模型返回的结构仍然无效：{error}") from error
                rejected = str(raw)[:1800]
                prompt += ("\n上一轮的输出未通过检查。根据下面的具体原因修订这一轮的结果，保留没有问题的事实。"
                           + "\n检查结果：" + str(error) + "\n上一轮待修订的数据：" + rejected)
