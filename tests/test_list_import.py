import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sync_pemons import parse_list_ids


class ListImportTests(unittest.TestCase):
    def test_exact_list_and_order(self):
        raw = "1:123:51:6,7|1:656602:2:Example:51:9,3,9,5#creators#2:0:10#hash"
        self.assertEqual(parse_list_ids(raw, "656602"), ["9", "3", "5"])

    def test_missing_list_rejected(self):
        for raw in ("-1", "1:123:51:6,7"):
            with self.assertRaises(RuntimeError):
                parse_list_ids(raw, "656602")

    def test_invalid_ids_rejected(self):
        for raw in ("1:656602:51:", "1:656602:51:4,nope", "1:656602:51:0"):
            with self.assertRaises(RuntimeError):
                parse_list_ids(raw, "656602")


if __name__ == "__main__":
    unittest.main()
