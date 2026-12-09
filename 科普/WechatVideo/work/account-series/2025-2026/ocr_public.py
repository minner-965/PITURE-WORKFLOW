"""Read text from images displayed by the verified public article via the local Windows OCR engine."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

libs=Path(__file__).resolve().parents[2]/'revision-tools'
sys.path[:0]=[str(libs/'winrt-ocr'),str(libs/'pylib')]
from PIL import Image
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage import FileAccessMode,StorageFile

async def recognize(engine,path):
    file=await StorageFile.get_file_from_path_async(str(path.resolve()))
    stream=await file.open_async(FileAccessMode.READ)
    try:
        decoder=await BitmapDecoder.create_async(stream)
        bitmap=await decoder.get_software_bitmap_async()
        try:
            result=await engine.recognize_async(bitmap)
            return [re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',line.text) for line in result.lines]
        finally:
            bitmap.close()
    finally:
        stream.close()

async def read_images(folder,post):
    engine=OcrEngine.try_create_from_language(Language('zh-Hans-CN'))
    if engine is None:
        raise RuntimeError('Chinese Windows OCR is unavailable')
    lines=[]
    with TemporaryDirectory() as temp:
        for image in sorted(folder.glob('slide-*.png')):
            with Image.open(image) as picture:
                max_edge=min(1900,OcrEngine.max_image_dimension)
                if max(picture.size)<=max_edge:
                    lines.extend(await recognize(engine,image))
                    continue
                width=min(max_edge,picture.width)
                height=round(picture.height*width/picture.width)
                scaled=picture.resize((width,height),Image.Resampling.LANCZOS)
                for y in range(0,height,max_edge-80):
                    strip=Path(temp)/'public-strip.png'
                    scaled.crop((0,y,width,min(y+max_edge,height))).save(strip)
                    lines.extend(await recognize(engine,strip))
    text='\n'.join(dict.fromkeys(line.strip() for line in lines if line.strip()))
    if text:
        data=json.loads(post.read_text('utf-8-sig'))
        data['imageText']=text
        temporary=post.with_suffix('.ocr-pending')
        temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
        os.replace(temporary,post)

if __name__=='__main__':
    asyncio.run(read_images(Path(sys.argv[1]),Path(sys.argv[2])))
