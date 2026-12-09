"""Resolve only the four locked historical films from hash-verified archives."""
import hashlib, json
from pathlib import Path
from brief import ROOT
from fresh_library import inspect

ALLOWED = frozenset(('08','10','11','12'))
ARCHIVE = Path('E:/MixCut-素材移除备份/20261130-包装类/files')
DOSAGE_MANIFEST = Path('E:/MixCut-素材移除备份/20261130/剂型补核/迁移清单.json')

def digest_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def resolve(codes, library):
    if not codes or not set(codes).issubset(ALLOWED):
        raise ValueError('历史归档只允许指定08、10、11、12')
    sources = {m['sha256']:m for m in library['media'] if m.get('sha256') and Path(m['path']).is_file()}
    dosage = json.loads(DOSAGE_MANIFEST.read_text('utf-8-sig'))['files']
    records=[]
    for code in codes:
        recipe_file = ROOT/('new/07-09镜头.json' if code=='08' else 'new/10-12镜头.json')
        recipe = json.loads(recipe_file.read_text('utf-8-sig'))[code]['shots']
        cutplan = json.loads((ROOT/'new'/code/'cutplan.json').read_text('utf-8-sig'))
        if len(recipe)!=len(cutplan) or any(not row['key'].startswith(spec[1]) for row,spec in zip(cutplan,recipe)):
            raise ValueError(f'{code} 历史镜头表与原锁定剪辑记录不一致')
        for row in cutplan:
            digest=row['key']
            if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
                raise ValueError('历史镜头缺少完整 SHA256')
            if digest in sources and digest_file(Path(sources[digest]['path'])) != digest:
                del sources[digest]
            if digest not in sources:
                candidates=list(ARCHIVE.glob(digest+'-*')) + [Path(x['backup']) for x in dosage if x.get('sha256')==digest]
                candidates=[p for p in candidates if p.is_file() and digest_file(p)==digest]
                if not candidates: raise FileNotFoundError(f'{code} 历史素材未找到同SHA归档：{digest}')
                path=candidates[0]; item,error=inspect((0,path.parent,path),{})
                if error or not item or item.get('sha256')!=digest: raise ValueError('历史归档校验失败：'+str(path))
                sources[digest]=item
                records.append({'episode':code,'sha256':digest,'archive':str(path)})
    # Local-only in-memory index. Never write archives into active index.
    return {**library,'media':list(sources.values())},records
