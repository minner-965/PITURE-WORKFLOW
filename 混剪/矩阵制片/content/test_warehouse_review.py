import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import visual_index
from store import sha


class WarehouseEvidenceTests(unittest.TestCase):
    def test_review_must_cover_interval_and_match_content(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            clip = folder / 'clip.mp4'
            clip.write_bytes(b'warehouse fixture')
            digest = sha(clip)
            evidence = folder / 'evidence.json'
            evidence.write_text(json.dumps({
                'source_kind': 'warehouse', 'sha256': digest,
                'source': 'warehouse/source.mp4', 'source_sha256': 'parent',
                'cleanup': {'output_sha256': digest},
            }), encoding='utf8')
            connection = sqlite3.connect(':memory:')
            connection.execute('CREATE TABLE verified_windows (sha TEXT,start REAL,end REAL,evidence TEXT,evidence_sha TEXT)')
            connection.execute('INSERT INTO verified_windows VALUES (?,?,?,?,?)',
                               (digest, 0.0, 4.0, str(evidence), sha(evidence)))
            with patch.object(visual_index, 'connect', return_value=connection), \
                 patch.object(visual_index, 'is_library_footage', return_value=True), \
                 patch('source_caption_guard.verify_auto_cleanup') as verify:
                result = visual_index.verified_warehouse_window(clip, digest, 1.0, 3.0)
                self.assertEqual(result['source_sha256'], 'parent')
                self.assertEqual((result['reviewed_start'], result['reviewed_end']), (0.0, 4.0))
                verify.assert_called_once()
                with self.assertRaises(ValueError):
                    visual_index.verified_warehouse_window(clip, digest, 3.0, 5.0)
                evidence.write_text('{}', encoding='utf8')
                with self.assertRaises(ValueError):
                    visual_index.verified_warehouse_window(clip, digest, 1.0, 3.0)
            connection.close()


if __name__ == '__main__':
    unittest.main()
