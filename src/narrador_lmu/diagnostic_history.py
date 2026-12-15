"""Append-only editorial history, separate from the compatible snapshot."""
import json
from datetime import datetime, timezone
from pathlib import Path


class DiagnosticHistory:
    def __init__(self, path, max_bytes=8*1024*1024, keep_files=32):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.keep_files = keep_files

    def append(self, row):
        day = datetime.fromtimestamp(row['unix_time'], timezone.utc).strftime('%Y%m%d')
        prefix = self.path.stem + '_history_'
        folder = self.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        candidates = sorted(folder.glob(prefix + day + '_[0-9][0-9][0-9][0-9][0-9][0-9].jsonl'))
        index = int(candidates[-1].stem.rsplit('_', 1)[1]) if candidates else 0
        target = folder / f'{prefix}{day}_{index:06d}.jsonl'
        if target.exists() and target.stat().st_size + len(payload) > self.max_bytes:
            target = folder / f'{prefix}{day}_{index+1:06d}.jsonl'
        with target.open('ab') as stream:
            stream.write(payload)
        files = sorted(folder.glob(prefix + '[0-9]'*8 + '_' + '[0-9]'*6 + '.jsonl'))
        for old in files[:-self.keep_files]:
            old.unlink(missing_ok=True)
