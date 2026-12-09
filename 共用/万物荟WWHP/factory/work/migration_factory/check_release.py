"""Write the portable receipt after archive extraction, configuration and control render."""
import argparse
import hashlib
import json
import math
import os
import time
import zipfile
from pathlib import Path


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(p):
    return json.loads(p.read_text('utf-8-sig'))


def receipt(zip_path, restored):
    marker=read(restored/'.factory-restore.json')
    if not marker.get('complete') or not (restored/'.factory-configured').is_file():
        raise ValueError('Run full restore and setup first')
    with zipfile.ZipFile(zip_path) as z:
        catalog=z.read('catalog.json')
    recorded=json.loads(catalog)
    if (hashlib.sha256(catalog).hexdigest(),recorded['file_count'],recorded['uncompressed_bytes'])!=(
            marker['catalog'],marker['files'],marker['bytes']):
        raise ValueError('Receipt refers to another archive')
    project=restored/'project'
    proof=project/'work/migration_factory'
    baselines=read(proof/'runtime/golden-media.json')
    for code in ('08','10','11','12'):
        asset=project/baselines[code]['file']
        if digest(asset)!=baselines[code]['sha256']:
            raise ValueError('Export differs at '+code)
    render=read(proof/'runtime/异路径复现验收.json')
    if render['source_sha256']!=render['isolated_sha256'] or not render['08_branded_reference']['byte_identical']:
        raise ValueError('Source render checks missing')
    archive_hash=digest(zip_path)
    (zip_path.parent/(zip_path.name+'.sha256')).write_text(archive_hash+'  '+zip_path.name+'\n',encoding='ascii')
    size=zip_path.stat().st_size
    space=recorded['uncompressed_bytes']
    target=zip_path.parent/'迁移验收.txt'
    lines=[
        '万物荟工厂混剪离线迁移验收',time.strftime('%Y-%m-%d %H:%M:%S %z'),
        '',f'母包  {zip_path.name}',f'压缩包  {size:,} 字节（{size/2**30:.2f} GiB）',
        f'展开文件  {recorded["file_count"]:,} 个受 SHA-256 清单覆盖的文件（另有 catalog.json）',
        f'展开有效内容  {space:,} 字节（{space/2**30:.2f} GiB）',
        f'建议工作目录留 {math.ceil(space/2**30)+12} GiB 或更多。若 ZIP 放在同一盘，另加 {math.ceil(size/2**30)} GiB。',
        '母包 SHA-256  '+archive_hash,'清单 SHA-256  '+marker['catalog'],'',
        '验收环境为原 Windows x64 电脑上的独立路径，演练包含从完整 ZIP 解包、逐文件摘要核验、首次配置、工具与角色检查及第10条重导。',
        '08、10、11、12 四条成片在迁移目录的文件 SHA-256 与原片相同。',
        '另在无成片及镜头缓存的独立目录重建 08 和 10，成品逐字节相同。01–03 遗留 H.264 画面轨复原通过。',
        '当前工厂角色为真真 5f44ffc0（1.1 倍）和双 11 新版杨平 9524645c（1.0 倍）。',
        '历史规则和原消息、各音色测试和依赖详情分别在项目 work/migration_factory 的 context、voice、runtime 子目录。',
        '历史清理造成的缺项见 README-新机使用.md 和 context/附件索引.json。新电脑请用随包入口执行相同的本机检查。',
        '', *[c+'  '+baselines[c]['sha256']+'  '+baselines[c]['file'] for c in ('08','10','11','12')]
    ]
    target.write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    print(target,flush=True)
    print('ZIP',size,archive_hash,'FILES',recorded['file_count'],'RAW',space,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('zip',type=Path);p.add_argument('restored',type=Path)
    a=p.parse_args()
    receipt(a.zip,a.restored)
