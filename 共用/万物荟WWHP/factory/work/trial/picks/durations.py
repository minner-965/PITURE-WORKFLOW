exec((__import__('pathlib').Path(__file__).parent/'contact.py').read_text('utf8').split('def sample')[0])
def duration(f):
    s=subprocess.run([str(ff.with_name('ffprobe.exe')),'-v','quiet','-show_entries','format=duration','-of','csv=p=0',str(f)],capture_output=True,text=True)
    try:return round(float(s.stdout),2)
    except:return 0
with concurrent.futures.ThreadPoolExecutor(3) as pool:
    db={}
    for g,files in bygroup.items():
        files=sorted([f for f in files if f.suffix.lower() in ['.mp4','.mov','.m4v','.avi']])
        db[g]=list(pool.map(duration,files))
        (p/'durations.json').write_text(json.dumps(db),encoding='utf8')
        print(g,flush=True)
