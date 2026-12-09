"""Remove non-runtime test and bytecode files from the staged offline runtime."""
import hashlib
from pathlib import Path
import shutil
import sys
import zipfile

archive = Path(sys.argv[1])
temp = archive.with_name('runtime.pruned.zip')
with zipfile.ZipFile(archive) as source, zipfile.ZipFile(temp, 'w') as target:
    for item in source.infolist():
        parts = [part.lower() for part in item.filename.replace('\\', '/').split('/')]
        if any(part in {'test', 'tests', '__pycache__'} for part in parts) or item.filename.lower().endswith('.pyc'):
            continue
        with source.open(item) as src, target.open(item, 'w') as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
temp.replace(archive)
h = hashlib.sha256()
with archive.open('rb') as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(block)
archive.with_suffix('.sha256').write_text(h.hexdigest() + '\n', encoding='ascii')
