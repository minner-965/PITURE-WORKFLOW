"""Run a paced Douyin keyword list, honoring completed searches and verification."""
import json
from pathlib import Path
import sys


def pending_results(keywords, search, completed=()):
    done = set(completed)
    for keyword in dict.fromkeys(keywords):
        if keyword not in done:
            yield keyword, search(keyword)


def main():
    sys.stdout.reconfigure(encoding='utf8')
    out_file, *keywords = sys.argv[1:]
    output = Path(out_file)
    data = json.loads(output.read_text('utf8')) if output.exists() else {}
    workspace = next((path for path in Path(__file__).resolve().parents
                      if (path/'矩阵制片/content/material_search.py').is_file()), Path('F:/codex'))
    sys.path.insert(0,str(workspace/'矩阵制片/content'))
    from material_search import search_material
    from store import atomic

    complete = [key for key,value in data.items() if not value.get('error')]
    for keyword, response in pending_results(keywords,lambda word:search_material(word,'抖音'),complete):
        data[keyword] = response
        atomic(output,json.dumps(data,ensure_ascii=False,indent=2))
        print(keyword,len(response.get('items',[])),response.get('error') or '',flush=True)
        if response.get('error'):
            break


if __name__=='__main__':
    main()
