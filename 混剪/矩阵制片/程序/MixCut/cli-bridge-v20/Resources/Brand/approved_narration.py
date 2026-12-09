"""Resolve explicitly auditioned narration from the stable local registry."""
import hashlib,json,wave
from contextlib import ExitStack
from pathlib import Path
from runtime_root import runtime_root

def _sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def load_approved_narration(variant, target_dir=None):
    """Return checked narration and sentence cues, or None if not registered."""
    from render import Speech
    from voice_timeline import pcm,join,RATE
    from v2_batches import script_hash
    registry=runtime_root()/'内容生产数据'/'已批准干声'/'登记.json'
    if not registry.is_file():return None
    data=json.loads(registry.read_text(encoding='utf-8-sig'))
    decision=variant.get('approval') or {}; digest=script_hash(variant)
    rows=[e for e in data['entries'] if e.get('variant_id')==variant.get('id') and
          e.get('approval_id')==decision.get('id') and e.get('text_hash')==digest]
    if not rows:return None
    if (len(rows)!=1 or decision.get('status')!='已通过' or variant.get('status')!='已通过'
            or decision.get('text_hash')!=digest):raise ValueError('已试听配音登记或审批无效')
    entry=rows[0]
    if variant.get('voice') and variant['voice']!=entry['voice']:
        return None  # A different enabled voice needs a fresh recording.
    proof=Path(entry['proof']);master=Path(entry['master']);folder=Path(entry['sentences_dir'])
    if _sha(proof)!=entry['proof_sha256']:raise ValueError('已试听配音凭据指纹改变')
    doc=json.loads(proof.read_text(encoding='utf-8-sig'))
    if (doc['variant_id']!=variant['id'] or doc['approval_id']!=decision['id'] or doc['text_hash']!=digest
        or variant.get('lines')!=doc['lines'] or doc['voice']!=entry['voice']):
        raise ValueError('稿件或审批与已试听配音不一致')
    with ExitStack() as stack:identity=Speech(stack).voice_identity(entry['voice'])
    if identity!=doc['voice_identity']:raise ValueError('试听配音音色与当前登记不一致')
    if doc['output_sha256']!=entry['master_sha256'] or _sha(master)!=entry['master_sha256']:
        raise ValueError('已试听干声指纹不一致')
    chunks=[];files=[]
    for index,row in enumerate(doc['sentences']):
        file=folder/f'sentence-{index:04d}.wav';data=pcm(file)
        if hashlib.sha256(data).hexdigest()!=row['final_pcm_sha256'] or len(data)//2!=row['final_samples']:
            raise ValueError(f'试听逐句 {index+1} 指纹不一致')
        chunks.append(data);files.append(file)
    if ''.join(row['text'] for row in doc['sentences'])!=''.join(doc['lines']):raise ValueError('试听逐句与稿件不一致')
    joined,starts,gaps=join([[data] for data in chunks])
    with wave.open(str(master),'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,RATE) or w.readframes(w.getnframes())!=joined:
            raise ValueError('试听整轨与已核验逐句不一致')
    if gaps!=doc['gaps']:raise ValueError('试听停顿信息不一致')
    cues=[(row['text'],str(file),start/RATE,(start+len(data)//2)/RATE)
          for row,file,start,data in zip(doc['sentences'],files,starts,chunks)]
    return {'cues':cues,'master':str(master),'master_sha256':entry['master_sha256'],'evidence':str(proof),
            'evidence_sha256':entry['proof_sha256'],'voice_identity':identity}
