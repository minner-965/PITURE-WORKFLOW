import sys
exec((__import__('pathlib').Path(__file__).parent/'contact.py').read_text('utf8').split('def sample')[0])
db=json.loads((p/'index.json').read_text('utf8'))
ts=json.loads((p/'durations.json').read_text())
def thumb(q):
    f,t=q
    b=subprocess.run([str(ff),'-loglevel','error','-threads','1','-ss',str(t),'-i',str(f),'-frames:v','1','-filter_threads','1','-vf','scale=111:110:force_original_aspect_ratio=decrease','-c:v','mjpeg','-threads','1','-f','image2pipe','-'],capture_output=True).stdout
    return Image.open(io.BytesIO(b)).convert('RGB') if b else None
ids={'opening':[0,3,4,7,8,9],'factory':[0,2,3,11,32,35,37,41,44,47,51,54,55,58,59,60],'vertical':[12,15,20,21,25,27,31,32,33,34],'expo':[4,8,11,16]}
for g,indices in ids.items():
    imgs=Image.new('RGB',(8*115,(len(indices)+1)//2*134),(26,26,26)); draw=ImageDraw.Draw(imgs)
    plans=[(db[g][i],round(min(x,ts[g][i]-0.2),2)) for i in indices for x in (0.5,2,4.5,7.5)]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for j,im in enumerate(pool.map(thumb,plans)):
            x=j%8*115;y=j//8*134
            if im:imgs.paste(im,(x+(115-im.width)//2,y))
            draw.text((x+13,y+111),f'{indices[j//4]} @ {plans[j][1]}',fill='white')
    imgs.save(p/f'detail-{g}.jpg',quality=85)
