import unittest
from v2_generation import source_service_warnings

class SourceWarningTests(unittest.TestCase):
    def test_source_warning_still_detects_unsupported_service(self):
        source="我们提供市场调研、配方研发。"
        v={"title_lines":[], "lines":["我们提供市场调研。"]}
        self.assertTrue(source_service_warnings(source, v, {"name":"万物荟", "selling_points":[], "proof_points":[]}))

if __name__ == "__main__": unittest.main()
