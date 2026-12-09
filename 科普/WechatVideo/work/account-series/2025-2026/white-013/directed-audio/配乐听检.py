import json
from pathlib import Path
import sys

p = Path(__file__).resolve().parent
sys.path.insert(0, str(p.parents[4] / "_kit"))
import science_treatments as t

score=json.loads((p/'配乐创作.json').read_text(encoding='utf8'));timing={'scenes':[{'start':s['start'],'end':s['end']} for s in score['sections']]};t.rank_score(p,score,timing);print('PASS',p,flush=True)
