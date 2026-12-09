"""Historical VoiceStudio session is disabled for current factory narration."""
from contextlib import contextmanager

@contextmanager
def studio():
    raise RuntimeError('工厂配音请使用音色登记及 content.render.Speech；旧角色实例不再启用')
    yield
