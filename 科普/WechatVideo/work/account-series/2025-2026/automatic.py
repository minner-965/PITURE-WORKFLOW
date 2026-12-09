"""Prepare text and invoke the authored science project workflow."""
from pathlib import Path
import json
import re
import sys
import subprocess
import brand_editor

def spoken(text):
    digits='零一二三四五六七八九'
    # Reading individual digits is appropriate for calendar years and technical identifiers.
    text=re.sub(r'([12]\d{3})(?=年)',lambda m:''.join(digits[int(x)] for x in m[0]),text)
    return text.replace('Q10','Q十').replace('；','。').replace(';','。')

def prepare(ep):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"_kit"))
    from science_workflow import visual_project
    visual_project(ep)
    plan=json.loads((ep/'plan.json').read_text('utf8'))
    if brand_editor.applies(plan['account'],{'序号':plan['number']}):
        brand_editor.validate(plan)
    (ep/'source-lines.txt').write_text('\n'.join(spoken(s['voice']) for s in plan['scenes'])+'\n','utf8')
    (ep/'build.py').write_text('from pathlib import Path\nimport sys\nep=Path(__file__).resolve().parent\nsys.path.insert(0,str(ep.parent))\nfrom automatic import build\nbuild(ep)\n','utf8')

def build(ep):
    ep=Path(ep)
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'_kit'))
    from science_workflow import render
    return render(ep,lambda args,**kwargs: subprocess.run(args,check=True,**kwargs),publish=True)
