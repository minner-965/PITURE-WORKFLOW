import unittest
from render import validate_unique_source_ranges

class UniqueSourceRanges(unittest.TestCase):
    def test_replay_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "源时间重复"):
            validate_unique_source_ranges([dict(sha="a",start=2,length=3),dict(sha="a",start=3,length=2)])
    def test_contiguous_is_allowed(self):
        validate_unique_source_ranges([dict(sha="a",start=0,length=3),dict(sha="a",start=3,length=2)])
    def test_alias_with_original_offsets_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_unique_source_ranges([dict(sha="a",source_sha="original",source_offset=10,start=0,length=3),dict(sha="b",source_sha="original",source_offset=11,start=0,length=2)])

if __name__ == "__main__": unittest.main()
